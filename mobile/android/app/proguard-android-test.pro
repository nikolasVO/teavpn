# AndroidX Test uses these compile-time annotations. They have no runtime behavior.
# Scope these R8 rules to the test APK; production shrinking remains unchanged.
-dontwarn com.google.errorprone.annotations.CanIgnoreReturnValue
-dontwarn com.google.errorprone.annotations.MustBeClosed
