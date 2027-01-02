"""Run the pinned Django Memcached methods and the Blood overlay on disposable local servers.

Requires Linux x86_64, CPython 3.11 (via uv), dpkg-deb, Blood 0.0.26,
the framework toolchain prerequisites and the pinned Django 5.2.20 source.
No privileged commands, service installation or network listeners.
"""
import argparse
import hashlib
import json
import re
import shutil
import platform
from pathlib import Path
from contextlib import contextmanager, ExitStack
from tempfile import TemporaryDirectory
import os, socket, subprocess, time
root = Path(__file__).parent.resolve()
@contextmanager
def servers(sysroot, logs):
    with TemporaryDirectory(prefix="briar.memcached.", dir="/tmp") as name, ExitStack() as stack:
        tmp=Path(name)
        env=dict(os.environ)
        for label in ('SOCKET',):
            path=tmp/(label+'.sock')
            stream=stack.enter_context((logs/(label+'.log')).open('wb'))
            process=subprocess.Popen(
                [str(sysroot/'usr/bin/memcached'),'-p','0','-U','0','-s',str(path),'-a','700','-t','1'],
                env=dict(os.environ,LD_LIBRARY_PATH=str(sysroot/'usr/lib/x86_64-linux-gnu')),
                stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,cwd=tmp)
            stack.callback(stop, process)
            for _ in range(150):
                if process.poll() is not None: raise RuntimeError(f'{label} server failed')
                # bind() publishes the path before listen() can accept clients.
                # Keep checking the child and require a real protocol response.
                with socket.socket(socket.AF_UNIX) as s:
                    s.settimeout(2)
                    try:
                        s.connect(str(path))
                    except (FileNotFoundError, ConnectionRefusedError):
                        pass
                    else:
                        s.sendall(b'version\r\n')
                        if s.recv(64).startswith(b'VERSION '):
                            break
                time.sleep(.02)
            else:raise RuntimeError('memcached did not become ready')
            env['BRIAR_MEMCACHED_'+label]=str(path)
        yield tmp,env
def stop(process):
    process.terminate()
    try:process.wait(timeout=4)
    except subprocess.TimeoutExpired:process.kill();process.wait()

PACKAGES = {'libevent-2.1-7t64_2.1.12-stable-9ubuntu2.3_amd64.deb': '8f358cc7ed3386eafe4a6be830d4b1552e35951466791c41e182d14850d9ff77', 'libevent-core-2.1-7t64_2.1.12-stable-9ubuntu2.3_amd64.deb': 'c458de82f1de8b144dec7092fc69a1f37375059319a04b4d1206077e438a9af1', 'memcached_1.6.24-1ubuntu0.3_amd64.deb': '64cacd463443178cd2bdfad36e604295c860cfe6f835b76bc886b2ad802178d3'}
LABELS = ['cache.tests.BaseMemcachedTests.test_close', 'cache.tests.BaseMemcachedTests.test_default_far_future_timeout', 'cache.tests.BaseMemcachedTests.test_default_never_expiring_timeout', 'cache.tests.BaseMemcachedTests.test_invalid_with_version_key_length', 'cache.tests.BaseMemcachedTests.test_location_multiple_servers', 'cache.tests.BaseMemcachedTests.test_memcached_deletes_key_on_failed_set', 'cache.tests.BaseMemcachedTests.test_set_many_returns_failing_keys', 'cache.tests.PyLibMCCacheTests.test_pylibmc_client_servers', 'cache.tests.PyLibMCCacheTests.test_pylibmc_options', 'cache.tests.PyMemcacheCacheTests.test_pymemcache_highest_pickle_version', 'cache.tests.PyMemcacheCacheTests.test_pymemcache_options']
SYMBOLS = ["socket","setsockopt","connect","recv","send","close"]

def stage(framework, build):
    build.mkdir()
    for path in framework.glob("*.blood"):
        if not path.name.endswith("_tests.blood"):
            shutil.copyfile(path, build/path.name)
    for name in ("package.lock", "blood-lint.json"):
        shutil.copyfile(framework/name, build/name)
    shutil.copytree(framework/"native", build/"native")
    package = build/"package.blood"
    text = package.read_text()
    if text.count("symbols: [") != 1:
        raise ValueError("Check the staging manifest's native symbol list")
    package.write_text(text.replace("symbols: [", "symbols: ["+json.dumps(SYMBOLS)[1:-1]+", "))
    # Reuse the optional Unix transport and staged FFI grants. No Redis daemon.
    unix = root.parent/"redis"/"redis_socket.blood"
    if not unix.is_file():
        raise ValueError(f"Missing Unix socket implementation {unix}")
    for source in sorted(unix.parent.glob("*.blood")):
        if not source.name.endswith("_tests.blood"):
            dest = build/source.name
            if dest.exists():
                raise ValueError(f"Duplicated source {source}")
            shutil.copyfile(source, dest)
    names=[]
    for source in sorted(root.glob("*.blood")):
        dest=build/source.name
        if dest.exists():
            raise ValueError(f"Duplicated source {source}")
        shutil.copyfile(source, dest)
        names.extend(re.findall(r'^test "([^"\\]+)"\s*\{', source.read_text(), re.M))
    if sorted(n[10:] for n in names if n.startswith("memcached ")) != LABELS or len(names) != len(set(names)):
        raise ValueError("Unexpected Memcached test selection")
    return sorted("briar."+n for n in names)

def extract(directory,sysroot):
    for name,expected in PACKAGES.items():
        path=directory/name
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError("Unexpected package digest: "+name)
        subprocess.run(["dpkg-deb","-x",path,sysroot],check=True)

def native(work, env, logs, expected, mode):
    with (logs/(mode+'.json')).open("wb") as stream:
        subprocess.run(["blood","test","--frozen","--engine","native","--"+mode,"--json"],
                       cwd=work,env=env,stdout=stream,check=True)
    data=json.loads((logs/(mode+".json")).read_bytes())
    engine = "release" if mode == "release" else "native"
    sanitizer = "none" if mode == "release" else mode
    if not (data["requested_engine"]==engine and data["scope"].lower()=="workspace"
            and data["sanitizer"]==sanitizer and data["release"]==(mode=="release")
            and data["ok"] and not any(data[k] for k in ("refused","skipped","cached","failed","omitted"))
            and data["picked"]==data["executed"]==data["passed"]==len(expected)
            and sorted(c["name"] for c in data["choices"])==expected
            and all(c["engine"]==engine and c["observation"]["stop"]=="Complete"
                    and c["observation"]["ran"]==1 for c in data["choices"])):
        raise ValueError("Incomplete Blood execution")
    print(f"{mode}: {len(expected)} passed", flush=True)

def reference(django,tmp,env,logs,python):
    labels=[]
    for label in LABELS:
        if "BaseMemcachedTests" in label:
            labels.extend(label.replace("BaseMemcachedTests", cls)
                          for cls in ("PyMemcacheCacheTests", "PyLibMCCacheTests"))
        else:
            labels.append(label)
    (logs/"concrete.txt").write_text("\n".join(sorted(labels))+"\n")
    (tmp/"memcached_settings.py").write_text(
        'from test_sqlite import *\nimport os\npath=os.environ["BRIAR_MEMCACHED_SOCKET"]\n'
        'CACHES={"default":{"BACKEND":"django.core.cache.backends.memcached.PyMemcacheCache",'
        '"LOCATION":path},"other":{"BACKEND":"django.core.cache.backends.memcached.PyLibMCCache",'
        '"LOCATION":path}}\n'
    )
    tests=django/"tests"
    settings=dict(env,PYTHONDONTWRITEBYTECODE="1",PYTHONPATH=f"{tmp}:{django}:{tests}")
    version=subprocess.check_output([python,"-c","import django; print(django.get_version())"],
                                    cwd=tests,env=settings,text=True).strip()
    if version!="5.2.20":
        raise ValueError("Expected Django 5.2.20")
    result=subprocess.run([python,"runtests.py","--parallel","1","--settings=memcached_settings",
                           "--verbosity","2",*labels],cwd=tests,env=settings,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,text=True,timeout=240)
    (logs/"reference.log").write_text(result.stdout)
    result.check_returncode()
    found=sorted(re.findall(r"\((cache\.tests\.(?:PyLibMCCacheTests|PyMemcacheCacheTests)\.test_\w+)\) \.\.\. ok$",result.stdout,re.M))
    if found!=sorted(labels) or "Ran 18 tests" not in result.stdout:
        raise ValueError("Missing or non-passing Django reference case")
    print("Django 5.2.20: 18 passed (11 definitions)",flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework",type=Path,default=root.parent/"framework")
    parser.add_argument("--django",type=Path,default=Path.home()/".cache/briar/django-source/django-5.2.20")
    parser.add_argument("--debs",type=Path,help="Existing directory of pinned Ubuntu amd64 packages")
    parser.add_argument("--logs",type=Path,required=True,help="A new evidence directory")
    args=parser.parse_args()
    if platform.system()!="Linux" or platform.machine()!="x86_64":
        raise RuntimeError("The Unix socket ABI requires x86_64 Linux")
    logs=args.logs.resolve()
    logs.mkdir(parents=True,exist_ok=False)
    with TemporaryDirectory(prefix="briar.memcached.build.",dir="/tmp") as name:
        tmp=Path(name)
        debs=args.debs
        if debs is None:
            debs=tmp/"packages"
            debs.mkdir()
            pins=[filename.rsplit("_",1)[0].replace("_","=",1).replace("%3a",":") for filename in PACKAGES]
            subprocess.run(["apt-get","download",*pins],cwd=debs,check=True)
        sysroot=tmp/"sysroot"
        extract(debs,sysroot)
        py=tmp/"env/bin/python"
        subprocess.run(["uv","venv","--python","3.11.14",py.parent.parent],cwd=tmp,check=True)
        subprocess.run(["uv","pip","install","--python",py,"--only-binary=:all:","--no-deps","asgiref==3.14.0",
                        "sqlparse==0.6.1","pymemcache==4.0.0","pylibmc==1.6.3"],cwd=tmp,check=True)
        work=tmp/"build"
        expected=stage(args.framework.resolve(),work)
        (logs/"labels.txt").write_text("\n".join(LABELS)+"\n")
        with servers(sysroot,logs) as (fixture,env):
            env.update(BLOOD_NO_VERDICT_CACHE="1")
            env.setdefault("BLOOD_JOBS","1")
            reference(args.django.resolve(),fixture,env,logs,py)
            for cmd in (["pkg","fetch"],["check","--frozen"],["lint","--frozen"]):
                with (logs/(cmd[0]+".log")).open("wb") as stream:
                    subprocess.run(["blood",*cmd],cwd=work,env=env,stdout=stream,stderr=subprocess.STDOUT,check=True)
            for mode in ("release","asan"):
                native(work,env,logs,expected,mode)

if __name__=="__main__":
    main()
