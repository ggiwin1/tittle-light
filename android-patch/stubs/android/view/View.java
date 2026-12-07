package android.view;
public class View { public View(android.content.Context c){}
  public void setOnClickListener(OnClickListener l){} public void setOnLongClickListener(OnLongClickListener l){}
  public void setPadding(int a,int b,int c,int d){} public void setAlpha(float a){} public void setBackgroundColor(int c){}
  public void setLayoutParams(ViewGroup.LayoutParams p){} public android.view.View getRootView(){return null;}
  public void setEnabled(boolean b){}
  public interface OnClickListener { void onClick(View v); }
  public interface OnLongClickListener { boolean onLongClick(View v); } }
