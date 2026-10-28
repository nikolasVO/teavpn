package app.teavpn.core

import java.net.URI

enum class AuthIssue { INVALID_EMAIL, SHORT_PASSWORD, LONG_PASSWORD, PASSWORD_MISMATCH }
object Validation {
    // Local form rules shared with iOS; the future API remains authoritative.
    private val email = Regex("""^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)+$""", RegexOption.IGNORE_CASE)
    fun email(value: String): Boolean = value.trim().length <= 254 && email.matches(value.trim())
    fun auth(email: String, password: String, repeat: String? = null): AuthIssue? = when {
        !email(email) -> AuthIssue.INVALID_EMAIL
        password.length < 8 -> AuthIssue.SHORT_PASSWORD
        password.length > 128 -> AuthIssue.LONG_PASSWORD
        repeat != null && repeat != password -> AuthIssue.PASSWORD_MISMATCH
        else -> null
    }
    fun httpsUrl(value: String): Boolean = runCatching {
        val uri = URI(value)
        uri.scheme.equals("https", ignoreCase = true) && !uri.host.isNullOrBlank() && uri.userInfo == null &&
            (uri.port == -1 || uri.port in 1..65535) &&
            !value.contains('\n') && !value.contains('\r')
    }.getOrDefault(false)
    fun telegramUrl(username: String): String? {
        val name = username.trim().removePrefix("@")
        return if (Regex("^[A-Za-z][A-Za-z0-9_]{4,31}$").matches(name)) "https://t.me/$name" else null
    }
    fun duration(seconds: Long): String {
        val s = seconds.coerceAtLeast(0)
        return "%02d:%02d:%02d".format(java.util.Locale.ROOT, s / 3600, (s / 60) % 60, s % 60)
    }
}
