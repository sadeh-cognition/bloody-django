"""Run the pinned Django Redis methods and the Blood overlay on disposable local servers.

Requires Linux x86_64, CPython 3.13 (via uv), dpkg-deb, Blood 0.0.26,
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
def wait_ready(process, path, label):
    """The socket path can exist before listen(). Require a protocol reply."""
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError(f"{label} server failed")
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(2)
            try:
                client.connect(str(path))
            except (FileNotFoundError, ConnectionRefusedError):
                pass
            else:
                client.sendall(b"*1\r\n$4\r\nPING\r\n")
                if client.recv(7, socket.MSG_WAITALL) == b"+PONG\r\n":
                    return
        time.sleep(.02)
    raise RuntimeError(f"{label} Redis did not become ready")


@contextmanager
def servers(sysroot, logs):
    with TemporaryDirectory(prefix="briar.redis.", dir="/tmp") as name, ExitStack() as stack:
        tmp=Path(name)
        env=dict(os.environ)
        for label in ('SOCKET','READER'):
            path=tmp/(label+'.sock')
            stream=stack.enter_context((logs/(label+'.log')).open('wb'))
            process=subprocess.Popen(
                [str(sysroot/'usr/bin/redis-server'),'--port','0','--unixsocket',str(path),
                 '--unixsocketperm','700','--save','','--appendonly','no','--dir',str(tmp)],
                env=dict(os.environ,LD_LIBRARY_PATH=str(sysroot/'usr/lib/x86_64-linux-gnu')),
                stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,cwd=tmp)
            stack.callback(stop, process)
            wait_ready(process, path, label)
            env['BRIAR_REDIS_'+label]=str(path)
        yield tmp,env
def stop(process):
    process.terminate()
    try:process.wait(timeout=4)
    except subprocess.TimeoutExpired:process.kill();process.wait()

PACKAGES = {'libjemalloc2_5.3.0-2build1_amd64.deb': '0cccf7701765b5a633b964ed551c2bd1c074cad17daea8fa20a4e9cad0adb5a8', 'liblzf1_3.6-4_amd64.deb': '253182d4718271565d6c24125f27dd93da56fce34b34d8226615cb3553bbe73f', 'redis-server_5%3a7.0.15-1ubuntu0.24.04.6_amd64.deb': '41b76c870a2c473d93c8e9215a741304b759685a62f0a0049a31dfa4e3f7813c', 'redis-tools_5%3a7.0.15-1ubuntu0.24.04.6_amd64.deb': '1fd4e4b5f1c458a25f36f5e129ac27c23a6c9f9aa0ade820468e79c694edd941'}
LABELS = ['cache.tests.RedisCacheTests.test_cache_client_class', 'cache.tests.RedisCacheTests.test_get_backend_timeout_method', 'cache.tests.RedisCacheTests.test_get_client', 'cache.tests.RedisCacheTests.test_get_connection_pool', 'cache.tests.RedisCacheTests.test_get_connection_pool_index', 'cache.tests.RedisCacheTests.test_incr_write_connection', 'cache.tests.RedisCacheTests.test_redis_pool_options', 'cache.tests.RedisCacheTests.test_serializer_dumps']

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
    names=[]
    for source in sorted(root.glob("*.blood")):
        dest=build/source.name
        if dest.exists():
            raise ValueError(f"Duplicated source {source}")
        shutil.copyfile(source, dest)
        names.extend(re.findall(r'^test "([^"\\]+)"\s*\{', source.read_text(), re.M))
    if sorted(n[6:] for n in names if n.startswith("redis ")) != LABELS or len(names) != len(set(names)):
        raise ValueError("Unexpected Redis test selection")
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
    (tmp/"redis_settings.py").write_text(
        'from test_sqlite import *\nimport os\n'
        'CACHES={"default":{"BACKEND":"django.core.cache.backends.redis.RedisCache",'
        '"LOCATION":"unix://"+os.environ["BRIAR_REDIS_SOCKET"]}}\n'
    )
    tests=django/"tests"
    settings=dict(env,PYTHONDONTWRITEBYTECODE="1",PYTHONPATH=f"{tmp}:{django}:{tests}")
    version=subprocess.check_output([python,"-c","import django; print(django.get_version())"],
                                    cwd=tests,env=settings,text=True).strip()
    if version!="5.2.20":
        raise ValueError("Expected Django 5.2.20")
    result=subprocess.run([python,"runtests.py","--parallel","1","--settings=redis_settings",
                           "--verbosity","2",*LABELS],cwd=tests,env=settings,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,text=True,timeout=240)
    (logs/"reference.log").write_text(result.stdout)
    result.check_returncode()
    found=sorted(re.findall(r"\((cache\.tests\.RedisCacheTests\.test_\w+)\) \.\.\. ok$",result.stdout,re.M))
    if found!=LABELS or "Ran 8 tests" not in result.stdout:
        raise ValueError("Missing or non-passing Django reference case")
    print("Django 5.2.20: 8 passed",flush=True)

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
    with TemporaryDirectory(prefix="briar.redis.build.",dir="/tmp") as name:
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
        subprocess.run(["uv","venv","--python","3.13.11",py.parent.parent],cwd=tmp,check=True)
        subprocess.run(["uv","pip","install","--python",py,"--no-deps","asgiref==3.14.0",
                        "sqlparse==0.6.1","redis==5.2.1"],cwd=tmp,check=True)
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
