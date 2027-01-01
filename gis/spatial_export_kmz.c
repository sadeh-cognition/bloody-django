// Fixed in-memory ZIP member. No host paths or filenames cross the ABI.
#include <gdal/cpl_conv.h>
#include <gdal/cpl_error.h>
#include <gdal/cpl_string.h>
#include <gdal/cpl_vsi.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

extern uint64_t briar_geotiff_identity(void);
extern void briar_driver_register(void);

enum { KMZ_LIMIT = 16777216, KML_LIMIT = 8388608 };

int32_t briar_spatial_export_kmz(int32_t extract,const uint8_t *input,uint64_t n,
                                  uint8_t *out,uint64_t capacity) {
    if ((extract!=0 && extract!=1) || !input || !n || !out || !capacity ||
        n>(extract ? KMZ_LIMIT : KML_LIMIT) || capacity>(extract ? KML_LIMIT : KMZ_LIMIT)) return -1;
    char path[96];
    snprintf(path,sizeof path,"/vsimem/briar-kmz-%llu.zip",
             (unsigned long long)briar_geotiff_identity());
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    int32_t result=-1;
    if (!extract) {
        void *zip=CPLCreateZip(path,NULL);
        if (!zip) goto done;
        int ok=CPLCreateFileInZip(zip,"doc.kml",NULL)==CE_None;
        if (ok) {
            ok=CPLWriteFileInZip(zip,input,(int)n)==CE_None;
            if (CPLCloseFileInZip(zip)!=CE_None) ok=0;
        }
        if (CPLCloseZip(zip)!=CE_None) ok=0;
        if (ok) {
            vsi_l_offset size=0;
            GByte *bytes=VSIGetMemFileBuffer(path,&size,FALSE);
            if (bytes && size && size<=KMZ_LIMIT) {
                if (size<=capacity) memcpy(out,bytes,(size_t)size);
                result=(int32_t)size;
            }
        }
    } else {
        // Only our generated receipt and its exact original length reach here.
        char member[128];
        snprintf(member,sizeof member,"/vsizip/%s/doc.kml",path);
        VSILFILE *f=VSIFileFromMemBuffer(path,(GByte *)input,n,FALSE);
        if (!f || VSIFCloseL(f)) goto done;
        char root[128];
        snprintf(root,sizeof root,"/vsizip/%s",path);
        char **entries=VSIReadDir(root);
        int valid=entries && CSLCount(entries)==1 && !strcmp(entries[0],"doc.kml");
        CSLDestroy(entries);
        if (!valid) goto done;
        f=VSIFOpenL(member,"rb");
        if (!f) goto done;
        uint8_t next=0;
        if (VSIFReadL(out,1,capacity,f)==capacity && !VSIFReadL(&next,1,1,f) && VSIFEofL(f))
            result=(int32_t)capacity;
        if (VSIFCloseL(f)) result=-1;
    }
done:
    VSIUnlink(path);
    CPLPopErrorHandler();
    return result;
}
