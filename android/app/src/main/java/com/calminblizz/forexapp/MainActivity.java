package com.calminblizz.forexapp;

import android.app.Activity;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Toast;

public class MainActivity extends Activity {
    private static final String HOME = "/data/data/com.termux/files/home";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setFitsSystemWindows(true);
        Button start = new Button(this);
        start.setText("Start engine");
        WebView web = new WebView(this);
        web.setWebViewClient(new WebViewClient());
        web.getSettings().setJavaScriptEnabled(true);
        start.setOnClickListener(v -> {
            startEngine();
            web.postDelayed(() -> web.loadUrl("http://127.0.0.1:8000"), 3000);
        });
        box.addView(start);
        box.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(box);
        requestPermissions(new String[]{"com.termux.permission.RUN_COMMAND"}, 1);
        web.loadUrl("http://127.0.0.1:8000");
    }

    private void startEngine() {
        Intent i = new Intent("com.termux.RUN_COMMAND");
        i.setClassName("com.termux", "com.termux.app.RunCommandService");
        i.putExtra("com.termux.RUN_COMMAND_PATH", "/data/data/com.termux/files/usr/bin/python");
        i.putExtra("com.termux.RUN_COMMAND_ARGUMENTS", new String[]{HOME + "/forexapp/engine/start.py"});
        i.putExtra("com.termux.RUN_COMMAND_BACKGROUND", true);
        try {
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i);
            else startService(i);
        } catch (Exception e) {
            Toast.makeText(this, "Termux error: " + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }
}
