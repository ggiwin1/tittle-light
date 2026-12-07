"""Insert the two TittlePatch calls into the decoded app's smali. Run: python3 -I hooks.py <decoded dir>"""
import os, re, sys

root = sys.argv[1]
P = "Lcom/clarityhk/tittle/patch/TittlePatch;"


def find(cls):
    rel = cls.replace(".", "/") + ".smali"
    for d in sorted(os.listdir(root)):
        if d.startswith("smali"):
            p = os.path.join(root, d, rel)
            if os.path.exists(p):
                return p
    sys.exit(f"not found: {cls}")


def method_span(src, sig):
    i = src.find(f".method {sig}") if sig.startswith(("public", "private", "protected")) else -1
    if i < 0:
        m = re.search(r"\.method [^\n]*" + re.escape(sig), src)
        if not m:
            sys.exit(f"method not found: {sig}")
        i = m.start()
    j = src.index(".end method", i)
    return i, j


def patch_main(path):
    src = open(path).read()
    if P in src:
        return "MainActivity already patched"
    i, j = method_span(src, "onCreate(Landroid/os/Bundle;)V")
    body = src[i:j]
    call = f"    invoke-static {{p0}}, {P}->attach(Landroid/app/Activity;)V\n\n"
    n = body.count("return-void")
    body = body.replace("    return-void", call + "    return-void")
    open(path, "w").write(src[:i] + body + src[j:])
    return f"MainActivity.onCreate: attach() before {n} return(s)"


def patch_scan(path):
    src = open(path).read()
    if P in src:
        return "ScanDevicesService already patched"
    i, j = method_span(src, "activeScan()V")
    body = src[i:j]
    m = re.search(r"\.(locals|registers) (\d+)\n", body)
    kind, n = m.group(1), int(m.group(2))
    if kind == "locals" and n < 1:
        body = body.replace(m.group(0), ".locals 1\n", 1)
    elif kind == "registers":
        body = body.replace(m.group(0), f".registers {n + 1}\n", 1)
    helper = re.search(r"invoke-virtual \{p0\}, (L[^;]+;->getHelper\(\)L[^;]+;)", src)
    ret = helper.group(1) if helper else \
        "Lcom/clarityhk/tittle/android/service/scan/ScanDevicesService;->getHelper()Lcom/j256/ormlite/android/apptools/OrmLiteSqliteOpenHelper;"
    call = (f"\n    invoke-virtual {{p0}}, {ret}\n\n    move-result-object v0\n\n"
            f"    invoke-static {{p0, v0}}, {P}->onScan(Landroid/content/Context;Ljava/lang/Object;)V\n")
    m = re.search(r"\.(locals|registers) \d+\n", body)
    body = body[:m.end()] + call + body[m.end():]
    open(path, "w").write(src[:i] + body + src[j:])
    return f"ScanDevicesService.activeScan: onScan() at the start (getHelper via {ret.split('->')[0]})"


print(patch_main(find("com.clarityhk.tittle.android.main.MainActivity")))
print(patch_scan(find("com.clarityhk.tittle.android.service.scan.ScanDevicesService")))
