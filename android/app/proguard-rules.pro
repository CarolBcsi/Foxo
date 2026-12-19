# Keep source file names and line numbers for readable crash reports
-keepattributes SourceFile,LineNumberTable

# ONNX Runtime Android
-keep class ai.onnxruntime.** { *; }

# Foxo Config & Game Pack
-keep class com.foxo.android.config.** { *; }
-keep class com.foxo.android.pack.** { *; }

# OkHttp & Okio
-dontwarn okhttp3.**
-dontwarn okio.**
-keep class okhttp3.** { *; }
-keep interface okhttp3.** { *; }
