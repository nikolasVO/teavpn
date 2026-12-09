-keep class com.caverock.androidsvg.** { *; }

# gomobile native bridge must retain JNI reflection entry points.
-keep class libXray.** { *; }
-keep class go.** { *; }

# The instrumentation runner resolves these shared tracing APIs by their class
# names. Keep the small shared bridge when testing the real minified release.
-keep class androidx.tracing.** { *; }
# AndroidX Test is a separate APK and calls the shared Kotlin runtime API.
# Keep its ABI while application classes remain minified and optimized.
-keep class kotlin.** { *; }
# The separate signed release-test APK exercises the managed VPN API directly.
# Preserve that ABI (including Kotlin object/companion fields and constructors)
# while the remaining application still uses the normal release optimizer.
-keep class app.teavpn.android.vpn.** { *; }
-keep class app.teavpn.android.vpn.GostNative { native <methods>; }
