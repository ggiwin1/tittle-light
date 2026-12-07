package org.json;
public class JSONObject { public JSONObject(){} public JSONObject(String s) throws JSONException {}
 public JSONArray optJSONArray(String k){return null;} public JSONArray getJSONArray(String k) throws JSONException {return null;}
 public int optInt(String k){return 0;} public int optInt(String k,int d){return 0;} public String optString(String k){return null;} public String optString(String k,String d){return null;}
 public java.util.Iterator<String> keys(){return null;} public JSONObject put(String k,Object v) throws JSONException {return this;} public JSONObject put(String k,int v) throws JSONException {return this;}
 public String toString(int i) throws JSONException {return null;} }
