package android.content;
public abstract class Context {
  public static final int MODE_PRIVATE = 0;
  public abstract SharedPreferences getSharedPreferences(String n, int m);
  public abstract Context getApplicationContext();
  public java.io.File getDatabasePath(String n){return null;}
  public java.io.File getExternalFilesDir(String t){return null;}
  public Object getSystemService(String n){return null;}
}
