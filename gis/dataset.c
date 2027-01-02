/*
 * Bounded, read-only OGR snapshot bridge. Paths used by GDAL are generated
 * here, under an isolated /vsimem directory. Only the borrowed buffers from
 * Blood are mounted. No mutable native object or pointer crosses the ABI.
 */
#include <gdal/gdal.h>
#include <gdal/ogr_api.h>
#include <gdal/ogr_srs_api.h>
#include <gdal/cpl_error.h>
#include <gdal/cpl_conv.h>
#include <gdal/cpl_minixml.h>
#include <gdal/cpl_vsi.h>
#include <math.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

extern void briar_driver_register(void);

enum { SOURCE_LIMIT = 8388608, FRAME_LIMIT = 4194304, VRT_LIMIT = 65536,
       LAYER_LIMIT = 16, FEATURE_LIMIT = 4096, CELL_LIMIT = 65536, FIELD_LIMIT = 128 };

typedef struct {
    uint8_t *data;
    uint64_t size, capacity;
    unsigned features, cells;
} Snapshot;

/* Retry a short caller buffer with a larger one. No invalid or truncated
 * frame is ever exposed by the Blood API. All scalars are little-endian. */
static int emit(Snapshot *s, const void *data, size_t n) {
    if (n > FRAME_LIMIT - s->size) return 0;
    if (n && s->size + n <= s->capacity) memcpy(s->data + s->size, data, n);
    s->size += n;
    return 1;
}
static int integer(Snapshot *s, uint64_t value) {
    uint8_t b[8];
    for (unsigned i = 0; i < 8; ++i) b[i] = (uint8_t)(value >> (i*8));
    return emit(s,b,sizeof b);
}
static int number(Snapshot *s, double value) {
    if (!isfinite(value)) return 0;
    uint64_t bits;
    _Static_assert(sizeof bits == sizeof value, "IEEE binary64 required");
    memcpy(&bits,&value,sizeof bits);
    return integer(s,bits);
}
static int text(Snapshot *s, const char *value, size_t limit) {
    if (!value) return 0;
    size_t n = strnlen(value,limit+1);
    return n <= limit && integer(s,n) && emit(s,value,n);
}

/* OGR opens the VRT child itself. Require a plain CSV header and
 * exclude alternate sniffed source formats (notably a second VRT). */
static int csv_input(const uint8_t *input, size_t size) {
    if (!input || !size || memchr(input,0,size) || memchr(input,'<',size) ||
        memchr(input,'>',size)) return 0;
    unsigned commas = 0;
    for (size_t i = 0; i < size && i < 8192; ++i) {
        uint8_t c = input[i];
        if (c == '\n' || c == '\r') return commas > 0;
        if (c == ',') ++commas;
        else if (!(c == '_' || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
                   (c >= '0' && c <= '9'))) return 0;
    }
    return 0;
}

/* VRT remains opt-in. Accept only simple OGR layers reading the named
 * sibling CSV in our virtual directory. Disallow arbitrary connections,
 * nested VRTs, SQL, external entities, options, and XML includes. */
static int simple_vrt(const uint8_t *data, size_t size, const char *csv) {
    if (!size || size > VRT_LIMIT || memchr(data,0,size) || memchr(data,'&',size)) return 0;
    char *xml = CPLMalloc(size+1);
    if (!xml) return 0;
    memcpy(xml,data,size);
    xml[size] = '\0';
    CPLXMLNode *root = strstr(xml,"<!") || strstr(xml,"<?") ? NULL : CPLParseXMLString(xml);
    CPLFree(xml);
    int ok = 0, count = 0;
    if (!root || root->psNext || root->eType != CXT_Element ||
        strcmp(root->pszValue,"OGRVRTDataSource")) goto done;
    for (const CPLXMLNode *layer = root->psChild; layer; layer = layer->psNext) {
        if (layer->eType != CXT_Element || strcmp(layer->pszValue,"OGRVRTLayer") ||
            ++count > LAYER_LIMIT) goto done;
        int seen_source = 0;
        for (const CPLXMLNode *item = layer->psChild; item; item = item->psNext) {
            if (item->eType == CXT_Attribute && !strcmp(item->pszValue,"name")) continue;
            if (item->eType != CXT_Element) goto done;
            if (!strcmp(item->pszValue,"SrcDataSource")) {
                const CPLXMLNode *attr = item->psChild;
                if (++seen_source != 1 || !attr || attr->eType != CXT_Attribute ||
                    strcmp(attr->pszValue,"relativeToVRT") || !attr->psChild ||
                    attr->psChild->eType != CXT_Text || strcmp(attr->psChild->pszValue,"1") ||
                    !attr->psNext || attr->psNext->eType != CXT_Text || attr->psNext->psNext ||
                    strcmp(attr->psNext->pszValue,csv)) goto done;
            } else if (!strcmp(item->pszValue,"GeometryType") || !strcmp(item->pszValue,"SrcLayer")) {
                if (!item->psChild || item->psChild->eType != CXT_Text || item->psChild->psNext) goto done;
            } else if (!strcmp(item->pszValue,"GeometryField")) {
                for (const CPLXMLNode *attr = item->psChild; attr; attr = attr->psNext) {
                    if (attr->eType != CXT_Attribute ||
                        (strcmp(attr->pszValue,"encoding") && strcmp(attr->pszValue,"x") &&
                         strcmp(attr->pszValue,"y") && strcmp(attr->pszValue,"z"))) goto done;
                }
            } else goto done;
        }
        if (!seen_source) goto done;
    }
    ok = count > 0;
done:
    if (root) CPLDestroyXMLNode(root);
    return ok;
}

static int field_value(Snapshot *s, OGRFeatureH feat, int index, OGRFieldType kind) {
    if (!OGR_F_IsFieldSetAndNotNull(feat,index)) return integer(s,0);
    if (!integer(s,1)) return 0;
    switch (kind) {
        case OFTInteger: case OFTInteger64:
            return integer(s,(uint64_t)OGR_F_GetFieldAsInteger64(feat,index));
        case OFTReal:
            return number(s,OGR_F_GetFieldAsDouble(feat,index));
        case OFTString:
            return text(s,OGR_F_GetFieldAsString(feat,index),131072);
        case OFTDateTime: case OFTDate: case OFTTime: {
            int y=0,m=0,d=0,h=0,minute=0,second=0,zone=0;
            if (!OGR_F_GetFieldAsDateTime(feat,index,&y,&m,&d,&h,&minute,&second,&zone)) return 0;
            return integer(s,y) && integer(s,m) && integer(s,d) && integer(s,h) &&
                integer(s,minute) && integer(s,second) && integer(s,zone);
        }
        default: return 0;
    }
}

static int feature(Snapshot *s, OGRFeatureH feat, const OGRFieldType *types, int count) {
    if (++s->features > FEATURE_LIMIT || (s->cells += (unsigned)count) > CELL_LIMIT ||
        OGR_F_GetFieldCount(feat) != count || !integer(s,1) || !integer(s,OGR_F_GetFID(feat))) return 0;
    OGRGeometryH geometry = OGR_F_GetGeometryRef(feat);
    size_t n = geometry ? OGR_G_WkbSizeEx(geometry) : 0;
    if ((geometry && !n) || n > 1048576 || !integer(s,n) || n > FRAME_LIMIT - s->size) return 0;
    if (n && s->size + n <= s->capacity &&
        OGR_G_ExportToWkb(geometry,wkbNDR,s->data + s->size) != OGRERR_NONE) return 0;
    s->size += n;
    for (int i = 0; i < count; ++i) if (!field_value(s,feat,i,types[i])) return 0;
    return 1;
}

static int layer_data(Snapshot *s, OGRLayerH layer) {
    if (!layer) return 0;
    OGRFeatureDefnH definition = OGR_L_GetLayerDefn(layer);
    if (!definition || !text(s,OGR_FD_GetName(definition),1024) ||
        !integer(s,(int32_t)OGR_FD_GetGeomType(definition))) return 0;
    OGRSpatialReferenceH srs = OGR_L_GetSpatialRef(layer);
    char *wkt = NULL;
    if (srs && OSRExportToWkt(srs,&wkt) != OGRERR_NONE) { CPLFree(wkt); return 0; }
    int success = text(s,wkt ? wkt : "",65536);
    CPLFree(wkt);
    if (!success) return 0;
    const char *authority = srs ? OSRGetAuthorityName(srs,NULL) : NULL;
    const char *code = authority && !strcmp(authority,"EPSG") ? OSRGetAuthorityCode(srs,NULL) : NULL;
    if (!text(s,code ? code : "",16)) return 0;
    int count = OGR_FD_GetFieldCount(definition);
    OGRFieldType types[FIELD_LIMIT];
    if (count < 0 || count > FIELD_LIMIT || !integer(s,count)) return 0;
    for (int i = 0; i < count; ++i) {
        OGRFieldDefnH f = OGR_FD_GetFieldDefn(definition,i);
        if (!f) return 0;
        types[i] = OGR_Fld_GetType(f);
        if (!text(s,OGR_Fld_GetNameRef(f),256) || !integer(s,types[i]) ||
            !integer(s,OGR_Fld_GetSubType(f)) || !integer(s,OGR_Fld_GetWidth(f)) ||
            !integer(s,OGR_Fld_GetPrecision(f))) return 0;
    }
    OGR_L_ResetReading(layer);
    OGREnvelope bounds = {0};
    int has_bounds = 0;
    for (;;) {
        CPLErrorReset();
        OGRFeatureH next = OGR_L_GetNextFeature(layer);
        if (!next) {
            if (CPLGetLastErrorType() >= CE_Failure) return 0;
            break;
        }
        int valid = feature(s,next,types,count);
        OGRGeometryH g = OGR_F_GetGeometryRef(next);
        if (valid && g && !OGR_G_IsEmpty(g)) {
            OGREnvelope b;
            OGR_G_GetEnvelope(g,&b);
            if (!has_bounds || b.MinX < bounds.MinX) bounds.MinX = b.MinX;
            if (!has_bounds || b.MaxX > bounds.MaxX) bounds.MaxX = b.MaxX;
            if (!has_bounds || b.MinY < bounds.MinY) bounds.MinY = b.MinY;
            if (!has_bounds || b.MaxY > bounds.MaxY) bounds.MaxY = b.MaxY;
            has_bounds = 1;
        }
        OGR_F_Destroy(next);
        if (!valid) return 0;
    }
    if (!integer(s,0) || !integer(s,has_bounds)) return 0;
    if (!has_bounds) return 1;
    return number(s,bounds.MinX) && number(s,bounds.MinY) && number(s,bounds.MaxX) && number(s,bounds.MaxY);
}

static int mount_file(char *name, const char *dir, const char *stem, const char *suffix,
                      const uint8_t *data, size_t n) {
    int length = snprintf(name,384,"%s/%s%s",dir,stem,suffix);
    if (length < 0 || length >= 384 || !data || !n) return 0;
    VSILFILE *file = VSIFileFromMemBuffer(name,(GByte *)data,n,FALSE);
    return file && VSIFCloseL(file) == 0;
}

/* Format 1 Shapefile, 2 DBF, 3 GeoJSON, 4 trusted local CSV VRT,
 * 5 in-memory SpatiaLite schema generated by SpatialCatalog.create(). The
 * latter has no exposed filesystem route or caller-provided database bytes. */
int32_t briar_ogr_dataset(const uint8_t *stem, uint64_t length,
    const uint8_t *data, uint64_t n, const uint8_t *secondary, uint64_t m,
    const uint8_t *index, uint64_t k, const uint8_t *projection, uint64_t p,
    int32_t format, uint8_t *out, uint64_t capacity) {
    if (!stem || !length || length > 128 || !data || !n || n > (format == 5 ? 33554432u : SOURCE_LIMIT) ||
        m > SOURCE_LIMIT || k > SOURCE_LIMIT || p > 65536 || !out ||
        !capacity || capacity > FRAME_LIMIT || format < 1 || format > 5) return -1;
    if (format == 5 && (m || k || p || n < 100 || memcmp(data,"SQLite format 3",16) ||
                        data[18] != 1 || data[19] != 1)) return -1;
    for (uint64_t i = 0; i < length; ++i) {
        uint8_t c = stem[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              c == '-' || c == '_' || (i && c == '.'))) return -1;
    }
    char base[129];
    memcpy(base,stem,length);
    base[length] = 0;
    const char *suffixes[] = {"",".shp",".dbf",".geojson",".vrt",".sqlite"};
    const char *driver = format == 5 ? "SQLite" : format == 4 ? "OGR_VRT" : format == 3 ? "GeoJSON" : "ESRI Shapefile";
    const char *allowed[] = { driver,NULL };
    static _Atomic uint64_t seq = 0;
    char directory[96], names[4][384] = {{0}};
    snprintf(directory,sizeof directory,"/vsimem/briar-vector-%llu",
             (unsigned long long)atomic_fetch_add(&seq,1));
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    GDALDatasetH ds = NULL;
    int32_t result = -1;
    if (VSIMkdir(directory,0700) != 0) goto done;
    if (format == 4) {
        char csv[144];
        snprintf(csv,sizeof csv,"%s.csv",base);
        if (!csv_input(secondary,m) || !simple_vrt(data,n,csv) ||
            !mount_file(names[1],directory,base,".csv",secondary,m)) goto cleanup;
    }
    if (format == 1) {
        if (!mount_file(names[1],directory,base,".dbf",secondary,m) ||
            !mount_file(names[2],directory,base,".shx",index,k) ||
            (p && !mount_file(names[3],directory,base,".prj",projection,p))) goto cleanup;
    }
    if (!mount_file(names[0],directory,base,suffixes[format],data,n)) goto cleanup;
    ds = GDALOpenEx(names[0],GDAL_OF_READONLY | GDAL_OF_VECTOR,allowed,NULL,NULL);
    if (!ds) goto cleanup;
    GDALDriverH selected = GDALGetDatasetDriver(ds);
    const char *name = selected ? GDALGetDriverShortName(selected) : NULL;
    const char *description = GDALGetDescription(ds);
    int count = GDALDatasetGetLayerCount(ds);
    Snapshot frame = {out,0,capacity,0,0};
    if (!name || strcmp(driver,name) || !description || strcmp(description,names[0]) ||
        count < 1 || count > LAYER_LIMIT || !text(&frame,name,64) || !integer(&frame,count)) goto cleanup;
    for (int i = 0; i < count; ++i) if (!layer_data(&frame,GDALDatasetGetLayer(ds,i))) goto cleanup;
    result = (int32_t)frame.size;
cleanup:
    if (ds) GDALClose(ds);
    for (int i = 0; i < 4; ++i) if (*names[i]) VSIUnlink(names[i]);
    VSIRmdir(directory);
done:
    CPLPopErrorHandler();
    return result;
}
