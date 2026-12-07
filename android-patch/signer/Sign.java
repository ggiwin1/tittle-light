import com.android.apksig.*; import java.io.*; import java.security.*; import java.security.cert.X509Certificate; import java.util.*;
public class Sign {
  public static void main(String[] a) throws Exception {
    // args: keystore.p12 storepass alias in.apk out.apk [minSdk]
    KeyStore ks = KeyStore.getInstance("PKCS12"); ks.load(new FileInputStream(a[0]), a[1].toCharArray());
    PrivateKey key = (PrivateKey) ks.getKey(a[2], a[1].toCharArray());
    X509Certificate cert = (X509Certificate) ks.getCertificate(a[2]);
    ApkSigner.SignerConfig sc = new ApkSigner.SignerConfig.Builder("CERT", key, Collections.singletonList(cert)).build();
    ApkSigner.Builder b = new ApkSigner.Builder(Collections.singletonList(sc)).setInputApk(new File(a[3])).setOutputApk(new File(a[4])).setV1SigningEnabled(true).setV2SigningEnabled(true);
    if (a.length > 5) b.setMinSdkVersion(Integer.parseInt(a[5]));
    b.build().sign();
    ApkVerifier.Result r = new ApkVerifier.Builder(new File(a[4])).build().verify();
    System.out.println("verified=" + r.isVerified() + " v1=" + r.isVerifiedUsingV1Scheme() + " v2=" + r.isVerifiedUsingV2Scheme());
    for (Object e : r.getErrors()) System.out.println("ERR " + e);
  }
}
