# kotlinx.serialization keeps what it needs through its own rules; the API classes are
# @Serializable. ZXing's scanner activity is referenced from the manifest.
-keep class com.journeyapps.barcodescanner.** { *; }
