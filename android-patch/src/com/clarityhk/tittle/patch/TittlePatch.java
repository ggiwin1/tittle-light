package com.clarityhk.tittle.patch;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.Enumeration;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Added to the official Tittle Light app (2.2.25) for Chad and Ben. Everything else in the app is
 * untouched. Two things live here:
 *  1. Find the cube on the network without resetting or re-pairing it, the way the desktop app
 *     does: a typed IP, the last IP that worked, the UDP 70 04 discovery packet, then a sweep of the
 *     local subnet for TCP 9999 (asking 60 01 00 and waiting for any answer). A cube that answers is
 *     added to the app's own device list, so the normal app connects to it.
 *  2. Dump the stock presets: log in is the app's own; this uses its token to read every emoji and
 *     mood group from app.tittlelight.com and saves the replies, a desktop-app preset pack, and a
 *     copy of the app's tittle.db to Download/TittleDump-<date>/.
 * A small "Tittle tools" button on the main screen opens both.
 */
public final class TittlePatch {
    private static final String TAG = "TittlePatch";
    private static final String PREFS = "tittle_patch";
    private static final int TCP_PORT = 9999;
    private static final int UDP_PORT = 10000;
    private static final String API = System.getProperty("tittle.api", "https://app.tittlelight.com/api/v1/");
    private static final String[] FALLBACK_PREFIXES = {
            "192.168.1", "192.168.0", "192.168.2", "192.168.4", "192.168.10", "192.168.50",
            "192.168.68", "192.168.86", "192.168.100", "10.0.0", "10.0.1", "10.1.1", "172.16.0"};
    private static volatile boolean busy;

    private TittlePatch() {
    }

    public interface Logger {
        void log(String line);
    }

    // ───────────────────────── hooks called from the app's own code ─────────────────────────

    /** Called at the end of MainActivity.onCreate: adds the "Tittle tools" button. */
    public static void attach(final Activity activity) {
        try {
            View content = activity.findViewById(0x01020002);          // android.R.id.content
            if (!(content instanceof FrameLayout)) {
                return;
            }
            Button b = new Button(activity);
            b.setText("Tittle tools");
            b.setTextSize(12f);
            b.setAlpha(0.85f);
            FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                    Gravity.BOTTOM | Gravity.LEFT);
            lp.bottomMargin = 8;
            lp.leftMargin = 8;
            b.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    showDialog(activity);
                }
            });
            ((FrameLayout) content).addView(b, lp);
        } catch (Throwable t) {
            Log.w(TAG, "attach failed", t);
        }
    }

    /** Called when the app starts its own device scan (ScanDevicesService.activeScan). */
    public static void onScan(final Context ctx, final Object dbHelper) {
        if (busy) {
            return;
        }
        new Thread(new Runnable() {
            public void run() {
                busy = true;
                try {
                    String ip = findCube(ctx, savedIp(ctx), false, new Logger() {
                        public void log(String line) {
                            Log.d(TAG, line);
                        }
                    });
                    if (ip != null) {
                        addDevice(ctx, dbHelper, ip, null);
                    }
                } catch (Throwable t) {
                    Log.w(TAG, "scan failed", t);
                } finally {
                    busy = false;
                }
            }
        }, "TittlePatchScan").start();
    }

    // ───────────────────────────────────────── dialog ─────────────────────────────────────────

    static void showDialog(final Activity activity) {
        final Handler ui = new Handler(Looper.getMainLooper());
        LinearLayout box = new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(40, 20, 40, 0);
        TextView info = new TextView(activity);
        info.setText("Cube IP (optional: leave empty to search the network). "
                + "In an emulator such as BlueStacks, type the IP the desktop app shows.");
        box.addView(info);
        final EditText ipField = new EditText(activity);
        ipField.setSingleLine(true);
        ipField.setInputType(InputType.TYPE_CLASS_PHONE);
        ipField.setHint("e.g. 192.168.1.50");
        ipField.setText(savedIp(activity));
        box.addView(ipField);
        final TextView logView = new TextView(activity);
        logView.setTextSize(11f);
        logView.setTextIsSelectable(true);
        ScrollView scroll = new ScrollView(activity);
        scroll.addView(logView);
        box.addView(scroll, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 700));

        final Logger logger = new Logger() {
            public void log(final String line) {
                Log.d(TAG, line);
                ui.post(new Runnable() {
                    public void run() {
                        logView.append(line + "\n");
                    }
                });
            }
        };
        final AlertDialog dialog = new AlertDialog.Builder(activity)
                .setTitle("Tittle tools")
                .setView(box)
                .setPositiveButton("Find cube", null)
                .setNeutralButton("Dump presets", null)
                .setNegativeButton("Close", null)
                .create();
        dialog.show();
        dialog.getButton(-1).setOnClickListener(new View.OnClickListener() {      // BUTTON_POSITIVE
            public void onClick(View v) {
                final String typed = String.valueOf(ipField.getText()).trim();
                saveIp(activity, typed);
                runBusy(logger, new Runnable() {
                    public void run() {
                        String ip = findCube(activity, typed, true, logger);
                        if (ip == null) {
                            logger.log("No cube found. Check it is on and on the same Wi-Fi, or type its IP.");
                            return;
                        }
                        saveIp(activity, ip);
                        Object db = dbHelper(activity, logger);
                        if (addDevice(activity, db, ip, logger)) {
                            logger.log("Added to the device list. Open Devices and pick \"Tittle " + ip + "\".");
                        }
                    }
                });
            }
        });
        dialog.getButton(-3).setOnClickListener(new View.OnClickListener() {      // BUTTON_NEUTRAL
            public void onClick(View v) {
                runBusy(logger, new Runnable() {
                    public void run() {
                        dumpPresets(activity, logger);
                    }
                });
            }
        });
    }

    private static void runBusy(final Logger logger, final Runnable job) {
        if (busy) {
            logger.log("Still working on the last request…");
            return;
        }
        new Thread(new Runnable() {
            public void run() {
                busy = true;
                try {
                    job.run();
                } catch (Throwable t) {
                    logger.log("Error: " + t);
                    Log.w(TAG, "job failed", t);
                } finally {
                    busy = false;
                }
            }
        }, "TittlePatch").start();
    }

    // ───────────────────────────────────────── finder ─────────────────────────────────────────

    static String findCube(Context ctx, String typed, boolean wide, Logger log) {
        String local = localIp();
        log.log("This device: " + (local == null ? "no Wi-Fi address" : local));
        Set<String> direct = new LinkedHashSet<String>();
        if (typed != null && typed.length() > 0) {
            direct.add(typed);
        }
        String last = prefs(ctx).getString("last_ip", "");
        if (last.length() > 0) {
            direct.add(last);
        }
        for (String ip : direct) {
            log.log("Trying " + ip + "…");
            if (probe(ip, 2000, 2000) != null) {
                return found(ctx, ip, log, "answered directly");
            }
        }
        sendDiscovery(local, direct, log);
        List<String> prefixes = new ArrayList<String>();
        if (local != null) {
            prefixes.add(local.substring(0, local.lastIndexOf('.')));
        }
        for (String ip : direct) {
            int dot = ip.lastIndexOf('.');
            if (dot > 0 && !prefixes.contains(ip.substring(0, dot))) {
                prefixes.add(ip.substring(0, dot));
            }
        }
        boolean emulator = local == null || local.startsWith("10.0.2.") || local.startsWith("10.0.3.")
                || local.startsWith("172.17.");
        if (wide && emulator) {
            log.log("Looks like an emulator network; also trying common home networks.");
            for (String p : FALLBACK_PREFIXES) {
                if (!prefixes.contains(p)) {
                    prefixes.add(p);
                }
            }
        }
        for (String prefix : prefixes) {
            log.log("Sweeping " + prefix + ".1-254 for port " + TCP_PORT + "…");
            String ip = sweep(prefix);
            if (ip != null) {
                return found(ctx, ip, log, "found by the subnet sweep");
            }
        }
        return null;
    }

    private static String found(Context ctx, String ip, Logger log, String how) {
        prefs(ctx).edit().putString("last_ip", ip).apply();
        log.log("Cube at " + ip + " (" + how + ").");
        return ip;
    }

    /** TCP 9999, send the status question 60 01 00, accept any answer. */
    static byte[] probe(String ip, int connectMs, int readMs) {
        Socket s = new Socket();
        try {
            s.connect(new InetSocketAddress(ip, TCP_PORT), connectMs);
            s.setSoTimeout(readMs);
            OutputStream out = s.getOutputStream();
            out.write(new byte[]{0x60, 0x01, 0x00, 0x0D, 0x0A});
            out.flush();
            byte[] buf = new byte[64];
            int n = s.getInputStream().read(buf);
            if (n <= 0) {
                return null;
            }
            byte[] r = new byte[n];
            System.arraycopy(buf, 0, r, 0, n);
            return r;
        } catch (Exception e) {
            return null;
        } finally {
            try {
                s.close();
            } catch (Exception ignored) {
            }
        }
    }

    private static String sweep(final String prefix) {
        final AtomicReference<String> hit = new AtomicReference<String>();
        ExecutorService pool = Executors.newFixedThreadPool(32);
        for (int i = 1; i < 255; i++) {
            final String ip = prefix + "." + i;
            pool.execute(new Runnable() {
                public void run() {
                    if (hit.get() == null && probe(ip, 350, 1500) != null) {
                        hit.compareAndSet(null, ip);
                    }
                }
            });
        }
        pool.shutdown();
        try {
            pool.awaitTermination(30, TimeUnit.SECONDS);
        } catch (InterruptedException ignored) {
        }
        return hit.get();
    }

    /** UDP 70 04 <our IP> CRLF to port 10000, broadcast and to any known IP. The app's own
     * listeners pick up the cube's answer when the network allows it. */
    private static void sendDiscovery(String local, Set<String> direct, Logger log) {
        if (local == null) {
            return;
        }
        try {
            String[] p = local.split("\\.");
            byte[] pkt = {0x70, 0x04, (byte) Integer.parseInt(p[0]), (byte) Integer.parseInt(p[1]),
                    (byte) Integer.parseInt(p[2]), (byte) Integer.parseInt(p[3]), 0x0D, 0x0A};
            DatagramSocket u = new DatagramSocket();
            u.setBroadcast(true);
            List<String> targets = new ArrayList<String>(direct);
            targets.add("255.255.255.255");
            for (String t : targets) {
                u.send(new DatagramPacket(pkt, pkt.length, InetAddress.getByName(t), UDP_PORT));
            }
            u.close();
            log.log("Sent the UDP discovery packet.");
        } catch (Exception e) {
            log.log("UDP discovery failed: " + e.getMessage());
        }
    }

    static String localIp() {
        try {
            Enumeration<NetworkInterface> ifs = NetworkInterface.getNetworkInterfaces();
            String best = null;
            for (NetworkInterface ni : Collections.list(ifs)) {
                if (!ni.isUp() || ni.isLoopback()) {
                    continue;
                }
                for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                    if (a instanceof Inet4Address && !a.isLoopbackAddress()) {
                        String ip = a.getHostAddress();
                        if (ni.getName().startsWith("wlan") || best == null) {
                            best = ip;
                        }
                    }
                }
            }
            return best;
        } catch (Exception e) {
            return null;
        }
    }

    // ───────────────────────────── the app's own device list (by reflection) ─────────────────────────────

    static Object dbHelper(Context ctx, Logger log) {
        try {
            Class<?> cls = Class.forName("com.clarityhk.tittle.support.utils.DatabaseHelper");
            try {
                Class<?> mgr = Class.forName("com.j256.ormlite.android.apptools.OpenHelperManager");
                return mgr.getMethod("getHelper", Context.class, Class.class).invoke(null, ctx, cls);
            } catch (Throwable t) {
                return cls.getConstructor(Context.class).newInstance(ctx);
            }
        } catch (Throwable t) {
            if (log != null) {
                log.log("Could not open the app's database: " + t);
            }
            return null;
        }
    }

    static boolean addDevice(Context ctx, Object db, String ip, Logger log) {
        try {
            Class<?> dev = Class.forName("com.clarityhk.tittle.android.device.Device");
            Constructor<?> c = dev.getConstructor(String.class, String.class, String.class, int.class);
            Object device = c.newInstance("Tittle " + ip, ip, "sniffed." + ip, 1);
            db.getClass().getMethod("saveDevice", dev).invoke(db, device);
            Intent intent = new Intent("scan_devices");                     // ServicePreferences.SCAN_DEVICES
            intent.putExtra("connectAction", 1);                            // ConnectIntentService: list updated
            Class<?> lbm = Class.forName("android.support.v4.content.LocalBroadcastManager");
            Object inst = lbm.getMethod("getInstance", Context.class).invoke(null, ctx);
            lbm.getMethod("sendBroadcast", Intent.class).invoke(inst, intent);
            return true;
        } catch (Throwable t) {
            if (log != null) {
                log.log("Could not add the cube to the device list: " + t);
            }
            Log.w(TAG, "addDevice", t);
            return false;
        }
    }

    // ───────────────────────────────────────── preset dump ─────────────────────────────────────────

    static String token(Logger log) {
        try {
            Class<?> prefs = Class.forName("com.clarityhk.tittle.support.utils.Prefs");
            Object inst = prefs.getMethod("getInstance").invoke(null);
            Object user = prefs.getMethod("getLoginUser").invoke(inst);
            if (user == null) {
                return null;
            }
            Method m = user.getClass().getMethod("getTokens");
            return (String) m.invoke(user);
        } catch (Throwable t) {
            log.log("Could not read the login token: " + t);
            return null;
        }
    }

    static void dumpPresets(Context ctx, Logger log) {
        String token = token(log);
        if (token == null || token.length() == 0) {
            log.log("Not logged in. Log in (or sign up) in the app first, then press Dump presets again.");
            return;
        }
        String stamp = new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
        File dir = outputDir(ctx, "TittleDump-" + stamp);
        if (dir == null) {
            log.log("No place to save files.");
            return;
        }
        log.log("Saving to " + dir.getAbsolutePath());
        StringBuilder report = new StringBuilder();
        JSONArray pack = new JSONArray();
        int total = 0;
        try {
            Http v = get(API + "auth/validate", token);
            line(log, report, "Token check: HTTP " + v.code);
            int[] types = {1, 0};
            for (int type : types) {
                String label = type == 1 ? "mood" : "emoji";
                Http g = get(API + "groups?type=" + type, token);
                write(new File(dir, "groups_type" + type + ".json"), g.body);
                JSONArray groups = arrayOf(g.body, "groups");
                line(log, report, label + " groups: HTTP " + g.code + ", " + groups.length() + " group(s)");
                for (int i = 0; i < groups.length(); i++) {
                    JSONObject grp = groups.getJSONObject(i);
                    int gid = grp.optInt("id");
                    Http a = get(API + "animations?group_id=" + gid, token);
                    write(new File(dir, "animations_group_" + gid + ".json"), a.body);
                    JSONArray anims = arrayOf(a.body, "animations");
                    line(log, report, "  group " + gid + " '" + grp.optString("name") + "': HTTP " + a.code
                            + ", " + anims.length() + " animation(s)");
                    for (int k = 0; k < anims.length(); k++) {
                        pack.put(toPreset(anims.getJSONObject(k), type, gid, log, report));
                        total++;
                    }
                }
            }
        } catch (Throwable t) {
            line(log, report, "Stopped: " + t);
        }
        try {
            JSONObject out = new JSONObject();
            out.put("format", "tittle-animation-pack");
            out.put("version", 1);
            out.put("source", "app.tittlelight.com via patched Android app");
            out.put("frame_order", "device");
            out.put("animations", pack);
            write(new File(dir, "tittle_presets.json"), out.toString(1).getBytes("UTF-8"));
        } catch (Throwable t) {
            line(log, report, "Could not write tittle_presets.json: " + t);
        }
        try {
            File db = ctx.getDatabasePath("tittle.db");
            if (db != null && db.exists()) {
                copy(db, new File(dir, "tittle.db"));
                line(log, report, "Copied the app's tittle.db (" + db.length() + " bytes).");
            }
        } catch (Throwable t) {
            line(log, report, "Could not copy tittle.db: " + t);
        }
        line(log, report, "Done: " + total + " animation(s). Copy the folder " + dir.getName()
                + " to your PC and open it in the desktop app (Originals → Open copied folder…).");
        try {
            write(new File(dir, "report.txt"), report.toString().getBytes("UTF-8"));
        } catch (Throwable ignored) {
        }
    }

    private static JSONObject toPreset(JSONObject a, int type, int gid, Logger log, StringBuilder report)
            throws Exception {
        JSONArray frames = a.optJSONArray("frames");
        List<JSONObject> ordered = new ArrayList<JSONObject>();
        if (frames != null) {
            for (int i = 0; i < frames.length(); i++) {
                ordered.add(frames.getJSONObject(i));
            }
        }
        Collections.sort(ordered, new java.util.Comparator<JSONObject>() {
            public int compare(JSONObject x, JSONObject y) {
                return x.optInt("frame_order") - y.optInt("frame_order");
            }
        });
        JSONArray hex = new JSONArray();
        for (JSONObject f : ordered) {
            byte[] buf = new byte[1536];
            try {
                JSONObject data = new JSONObject(f.optString("data", "{}"));
                Iterator<String> keys = data.keys();
                while (keys.hasNext()) {
                    String key = keys.next();
                    int idx = Integer.parseInt(key);
                    JSONArray rgb = data.getJSONArray(key);
                    if (idx >= 0 && idx < 512) {
                        for (int c = 0; c < 3; c++) {
                            buf[idx * 3 + c] = (byte) Math.max(0, Math.min(255, rgb.getInt(c)));
                        }
                    }
                }
            } catch (Exception e) {
                continue;
            }
            hex.put(toHex(buf));
        }
        int ti = a.optInt("time_interval", 50);
        if (ti == 0) {
            ti = 50;
        }
        JSONObject p = new JSONObject();
        p.put("format", "tittle-animation");
        p.put("version", 1);
        p.put("name", (type == 1 ? "Mood · " : "Emoji · ") + a.optString("name", String.valueOf(a.optInt("id"))));
        p.put("interval_ms", ti * 10);
        p.put("intensity", 255);
        p.put("opcode", type == 1 ? "0x50" : "0x20");
        p.put("anim_id", a.optInt("id"));
        p.put("anim_version", a.optInt("version", 1));
        p.put("group_id", a.optInt("group_id", gid));
        p.put("raw_interval", ti & 0xFF);
        p.put("frame_order", "device");
        String link = a.optString("binary_data", "");
        if (link.startsWith("http")) {
            Http b = get(link, null);
            line(log, report, "    " + a.optInt("id") + " '" + a.optString("name") + "': binary data HTTP " + b.code);
            if (b.code == 200 && b.body.length > 0) {
                p.put("raw_binary_b64", base64(b.body));
            }
        }
        p.put("frames", hex);
        return p;
    }

    // ───────────────────────────────────────── helpers ─────────────────────────────────────────

    static final class Http {
        int code;
        byte[] body = new byte[0];
    }

    static Http get(String url, String token) {
        Http h = new Http();
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(30000);
            c.setReadTimeout(30000);
            c.setRequestProperty("Accept", "application/json");
            if (token != null) {
                c.setRequestProperty("Authorization", "Token token=" + token);
            }
            h.code = c.getResponseCode();
            InputStream in = h.code >= 400 ? c.getErrorStream() : c.getInputStream();
            if (in != null) {
                h.body = readAll(in);
            }
        } catch (Exception e) {
            h.code = -1;
            try {
                h.body = String.valueOf(e).getBytes("UTF-8");
            } catch (Exception ignored) {
            }
        } finally {
            if (c != null) {
                c.disconnect();
            }
        }
        return h;
    }

    private static JSONArray arrayOf(byte[] body, String key) {
        try {
            JSONArray a = new JSONObject(new String(body, "UTF-8")).optJSONArray(key);
            return a == null ? new JSONArray() : a;
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    private static void line(Logger log, StringBuilder report, String s) {
        log.log(s);
        report.append(s).append('\n');
    }

    private static File outputDir(Context ctx, String name) {
        File[] bases = {Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                ctx.getExternalFilesDir(null)};
        for (File base : bases) {
            if (base == null) {
                continue;
            }
            File d = new File(base, name);
            if (d.mkdirs() || d.isDirectory()) {
                File test = new File(d, ".write-test");
                try {
                    write(test, new byte[]{1});
                    test.delete();
                    return d;
                } catch (Exception ignored) {
                }
            }
        }
        return null;
    }

    private static void write(File f, byte[] data) throws Exception {
        FileOutputStream out = new FileOutputStream(f);
        try {
            out.write(data);
        } finally {
            out.close();
        }
    }

    private static void copy(File from, File to) throws Exception {
        FileInputStream in = new FileInputStream(from);
        try {
            write(to, readAll(in));
        } finally {
            in.close();
        }
    }

    private static byte[] readAll(InputStream in) throws Exception {
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) {
            bo.write(buf, 0, n);
        }
        return bo.toByteArray();
    }

    private static String toHex(byte[] b) {
        char[] d = "0123456789abcdef".toCharArray();
        char[] out = new char[b.length * 2];
        for (int i = 0; i < b.length; i++) {
            out[i * 2] = d[(b[i] >> 4) & 15];
            out[i * 2 + 1] = d[b[i] & 15];
        }
        return new String(out);
    }

    private static String base64(byte[] data) {
        String t = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < data.length; i += 3) {
            int b0 = data[i] & 255;
            int b1 = i + 1 < data.length ? data[i + 1] & 255 : 0;
            int b2 = i + 2 < data.length ? data[i + 2] & 255 : 0;
            sb.append(t.charAt(b0 >> 2)).append(t.charAt(((b0 & 3) << 4) | (b1 >> 4)));
            sb.append(i + 1 < data.length ? t.charAt(((b1 & 15) << 2) | (b2 >> 6)) : '=');
            sb.append(i + 2 < data.length ? t.charAt(b2 & 63) : '=');
        }
        return sb.toString();
    }

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static String savedIp(Context ctx) {
        return prefs(ctx).getString("cube_ip", "");
    }

    static void saveIp(Context ctx, String ip) {
        prefs(ctx).edit().putString("cube_ip", ip == null ? "" : ip).apply();
    }
}
