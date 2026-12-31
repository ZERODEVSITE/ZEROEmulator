import hashlib, os, shutil, subprocess, time, urllib.request, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(os.environ.get("SystemDrive", "C:") + "/ZEROEmulator")
SDK, AVD = ROOT / "sdk", ROOT / "avd"
REPO = "https://dl.google.com/android/repository/"
SERIAL, PORT = "emulator-5580", "5580"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROFILES = {"خفيف": (1536, 480, 854, 220), "متوازن": (2048, 720, 1280, 280),
            "قوي": (3072, 1080, 1920, 420)}
ENV = dict(os.environ, ANDROID_SDK_ROOT=str(SDK), ANDROID_HOME=str(SDK), ANDROID_AVD_HOME=str(AVD))
ADB = SDK / "platform-tools/adb.exe"
EMU = SDK / "emulator/emulator.exe"

def run(*args, timeout=300):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, errors="replace",
                       env=ENV, creationflags=NOWIN, timeout=timeout)
    return (r.stdout + r.stderr).strip()

def adb(*args, **kw):
    return run(ADB, "-s", SERIAL, *args, **kw)

def image_dir(tag):
    return SDK / f"system-images/android-30/{tag}"

def missing(tag):
    need = [("platform-tools", ADB), ("emulator", EMU),
            (f"system-images;android-30;{tag};x86_64", image_dir(tag) / "x86_64/system.img")]
    return [(name, path) for name, path in need if not path.exists()]

def find_package(name, tag):
    if name.startswith("system"):
        index = REPO + f"sys-img/{'android' if tag == 'default' else tag}/sys-img2-3.xml"
    else:
        index = REPO + "repository2-3.xml"
    with urllib.request.urlopen(index, timeout=60) as f:
        root = ET.fromstring(f.read())
    for pkg in root.iter("remotePackage"):
        channel = pkg.find("channelRef")
        if pkg.get("path") != name or (channel is not None and channel.get("ref") != "channel-0"):
            continue
        for arc in pkg.iter("archive"):
            if arc.findtext("host-os") in (None, "windows"):
                c = arc.find("complete")
                return urljoin(index, c.findtext("url")), c.findtext("checksum"), int(c.findtext("size"))
    raise RuntimeError(f"لم يتم العثور على المكوّن: {name}")

def download(name, tag, report):
    url, checksum, size = find_package(name, tag)
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp, sha, done = ROOT / "download.zip", hashlib.sha1(), 0
    with urllib.request.urlopen(url, timeout=60) as src, open(tmp, "wb") as out:
        while chunk := src.read(1 << 20):
            out.write(chunk); sha.update(chunk); done += len(chunk)
            report(f"جاري تنزيل {name.split(';')[0]}", int(done * 100 / size))
    if sha.hexdigest() != checksum:
        raise RuntimeError("الملف المنزّل تالف، أعد المحاولة")
    report("جاري فك الضغط", -1)
    dest = image_dir(tag) if name.startswith("system") else SDK
    staging = ROOT / "staging"
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(tmp) as z:
        z.extractall(staging)
    dest.mkdir(parents=True, exist_ok=True)
    for item in staging.iterdir():
        shutil.rmtree(dest / item.name, ignore_errors=True)
        item.rename(dest / item.name)
    shutil.rmtree(staging, ignore_errors=True)
    tmp.unlink()

def write_avd(tag, profile):
    ram, w, h, dpi = PROFILES[profile]
    home = AVD / f"zero_{tag}.avd"
    home.mkdir(parents=True, exist_ok=True)
    (SDK / "platforms").mkdir(exist_ok=True)
    (AVD / f"zero_{tag}.ini").write_text(
        f"avd.ini.encoding=UTF-8\npath={home}\ntarget=android-30\n", "utf-8")
    cfg = {"abi.type": "x86_64", "hw.cpu.arch": "x86_64", "hw.cpu.ncore": min(4, os.cpu_count() or 2),
           "image.sysdir.1": f"system-images/android-30/{tag}/x86_64/", "tag.id": tag,
           "hw.ramSize": ram, "hw.lcd.width": w, "hw.lcd.height": h, "hw.lcd.density": dpi,
           "disk.dataPartition.size": "4G", "hw.keyboard": "yes", "hw.mainKeys": "no",
           "hw.camera.back": "none", "hw.camera.front": "none", "hw.audioInput": "no"}
    (home / "config.ini").write_text("".join(f"{k}={v}\n" for k, v in cfg.items()), "utf-8")
    return f"zero_{tag}"

def running():
    return ADB.exists() and adb("get-state") == "device"

def stop():
    if ADB.exists():
        adb("emu", "kill", timeout=30)

def launch(apk, tag, profile, report):
    from pyaxmlparser import APK
    package = APK(str(apk)).package
    for name, _ in missing(tag):
        download(name, tag, report)
    if not running():
        check = run(EMU, "-accel-check")
        if "is installed and usable" not in check:
            raise RuntimeError("تسريع المعالج غير مفعّل. فعّل Virtualization من BIOS "
                               "وفعّل Windows Hypervisor Platform ثم أعد التشغيل.\n" + check)
        name = write_avd(tag, profile)
        log = open(ROOT / "emulator.log", "w")
        proc = subprocess.Popen([str(EMU), "-avd", name, "-port", PORT, "-gpu", "auto",
                                 "-no-boot-anim", "-no-snapshot", "-no-audio"],
                                env=ENV, stdout=log, stderr=log, creationflags=NOWIN)
        report("جاري تشغيل أندرويد (أول مرة قد تأخذ عدة دقائق)", -1)
        end = time.time() + 600
        while not (running() and adb("shell", "getprop", "sys.boot_completed") == "1"):
            if proc.poll() is not None or time.time() > end:
                raise RuntimeError(f"فشل تشغيل المحاكي. راجع {ROOT / 'emulator.log'}")
            time.sleep(3)
    report("جاري تثبيت التطبيق", -1)
    out = adb("install", "-r", "-g", apk, timeout=600)
    if "Success" not in out:
        hint = "\nالتطبيق لمعالجات ARM فقط، اختر وضع توافق ARM." if "NO_MATCHING_ABIS" in out else ""
        raise RuntimeError("فشل التثبيت: " + out[-300:] + hint)
    adb("shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")
    report(f"التطبيق يعمل الآن: {package}", 100)
