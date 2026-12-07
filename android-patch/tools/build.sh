#!/usr/bin/env bash
# Build the patched Tittle Light APK.
#   build.sh <original.apk> <out.apk>
# Needs: java, apktool.jar, smali/baksmali + dx jars, apksig signer (paths below), python3.
set -euo pipefail
IN=$(realpath "$1"); OUT=$(realpath -m "$2")
HERE=$(cd "$(dirname "$0")/.." && pwd)
TOOLS=${TOOLS:-/tmp/tools}
WORK=$(mktemp -d /tmp/tittle-build.XXXX)
echo "work dir: $WORK"

# 1. compile the add-on (TittlePatch.java) against the stub framework, dex it, turn it into smali
mkdir -p "$WORK/stubcls" "$WORK/cls" "$WORK/dex"
javac -nowarn --release 8 -d "$WORK/stubcls" $(find "$HERE/stubs" -name '*.java')
javac -nowarn --release 8 -cp "$WORK/stubcls" -d "$WORK/cls" $(find "$HERE/src" -name '*.java')
java -cp "$TOOLS/lib/dalvik-dx.jar" com.android.dx.command.Main --dex --min-sdk-version=16 \
     --output="$WORK/dex/patch.dex" "$WORK/cls"
java -cp "$TOOLS/lib/*" org.jf.baksmali.Main d "$WORK/dex/patch.dex" -o "$WORK/patch_smali"

# 2. decode the app's code only (-r keeps resources and the manifest byte-for-byte)
java -jar "$TOOLS/apktool.jar" d -r -f "$IN" -o "$WORK/app"
LAST=$(ls -d "$WORK"/app/smali* | sort -V | tail -1)
N=$(basename "$LAST" | sed 's/smali_classes//; s/^smali$/1/')
NEW="$WORK/app/smali_classes$((N + 1))"            # own dex file: no 64K method limit worries
mkdir -p "$NEW" && cp -r "$WORK/patch_smali/." "$NEW/"

# 3. hooks: MainActivity.onCreate -> TittlePatch.attach, ScanDevicesService.activeScan -> TittlePatch.onScan
python3 -I "$HERE/tools/hooks.py" "$WORK/app"

# 4. rebuild, sign with a debug key (v1 + v2), verify
mkdir -p "$WORK/signer" && javac -nowarn -cp "$TOOLS/lib/apksig.jar" -d "$WORK/signer" "$HERE/signer/Sign.java"
java -jar "$TOOLS/apktool.jar" b "$WORK/app" -o "$WORK/unsigned.apk"
KS="$HERE/debug.p12"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -keystore "$KS" -storetype PKCS12 -storepass android -alias debug -keyalg RSA \
          -keysize 2048 -validity 10000 -dname "CN=Tittle patched debug" >/dev/null
fi
java -cp "$TOOLS/lib/apksig.jar:$WORK/signer" Sign "$KS" android debug "$WORK/unsigned.apk" "$OUT" 16
sha256sum "$OUT"
