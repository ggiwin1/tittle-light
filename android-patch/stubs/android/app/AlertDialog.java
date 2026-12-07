package android.app;
public class AlertDialog implements android.content.DialogInterface {
  public void dismiss(){} public void show(){} public android.widget.Button getButton(int w){return null;}
  public boolean isShowing(){return false;}
  public static class Builder { public Builder(android.content.Context c){}
    public Builder setTitle(CharSequence t){return this;} public Builder setView(android.view.View v){return this;}
    public Builder setPositiveButton(CharSequence t, android.content.DialogInterface.OnClickListener l){return this;}
    public Builder setNegativeButton(CharSequence t, android.content.DialogInterface.OnClickListener l){return this;}
    public Builder setNeutralButton(CharSequence t, android.content.DialogInterface.OnClickListener l){return this;}
    public AlertDialog create(){return null;} }
}
