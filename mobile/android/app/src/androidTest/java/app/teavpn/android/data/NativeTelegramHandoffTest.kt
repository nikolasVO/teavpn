package app.teavpn.android.data

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.net.URI
import java.security.MessageDigest
import java.util.UUID

/** Opt-in real HTTPS protocol check. Creates an expiring anonymous request, without opening Telegram or authorizing anyone. */
@RunWith(AndroidJUnit4::class)
class NativeTelegramHandoffTest {
    @Test fun shippingClientStartsAndPollsPendingTelegramRequest() = runBlocking {
        assumeTrue(InstrumentationRegistry.getArguments().getString("nativeTelegramLive") == "true")
        val api = HttpNativeAccountApi(UUID.randomUUID().toString(), "TeaVPN Android handoff test")
        val verifier = NativePkce.verifier()
        val pending = api.startTelegram(verifier)
        val uri = URI(pending.verificationUrl)
        assertTrue(uri.scheme == "https" && uri.host == "vpntea.store" && uri.port == -1 && uri.rawUserInfo == null)
        assertTrue(uri.rawQuery == null && uri.fragment == null)
        assertTrue(uri.path == "/api/mobile/v1/auth/telegram/open/${pending.requestId}")
        assertTrue(pending.requestId.matches(Regex("mra_[A-Za-z0-9_-]{24}")))
        assertTrue(pending.deviceCode.matches(Regex("mdd_[A-Za-z0-9_-]{43}")))
        assertTrue(pending.userCode.matches(Regex("[A-F0-9]{4}-[A-F0-9]{4}")))
        assertTrue(pending.intervalSeconds in 3..15)
        assertTrue(MessageDigest.isEqual(verifier.toByteArray(Charsets.US_ASCII), pending.verifier.toByteArray(Charsets.US_ASCII)))
        val result = api.pollTelegram(pending)
        assertTrue(result is NativeTelegramPoll.Pending && result.intervalSeconds in 3..15)
        // Do not log credentials, launch a browser, open the bot, send messages, or approve the request.
    }
}
