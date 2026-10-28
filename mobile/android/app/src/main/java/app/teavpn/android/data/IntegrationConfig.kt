package app.teavpn.android.data

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import app.teavpn.android.BuildConfig
import app.teavpn.core.Validation

object IntegrationConfig {
    val website: String get() = BuildConfig.WEBSITE_URL
    val checkout: String get() = BuildConfig.CHECKOUT_URL.ifBlank { website }
    val support: String? get() = Validation.telegramUrl(BuildConfig.SUPPORT_USERNAME)
    val externalPurchaseAllowed: Boolean get() = BuildConfig.ALLOW_EXTERNAL_PURCHASE && app.teavpn.core.DistributionPolicy.canOpenPurchase(BuildConfig.FLAVOR)
}

/** No fabricated support handle or browser-based bypass for the Google Play variant. */
object ExternalLinks {
    fun open(context: Context, url: String?): Boolean {
        if (url == null || !Validation.httpsUrl(url)) return false
        return try {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        } catch (_: ActivityNotFoundException) { false }
          catch (_: SecurityException) { false }
    }
}
