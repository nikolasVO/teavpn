package app.teavpn.verification

import app.teavpn.core.*
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.first

/** Runs without Android, Gradle, JUnit or any network access. */
object CoreChecks {
    suspend fun runAll(): Int {
        var assertions=0
        fun expect(condition:Boolean, description:String) {
            check(condition){description};assertions++
        }
        expect(Validation.email("hello@example.com"),"email: valid")
        expect(Validation.email("  hello@example.com  "),"email: trim")
        listOf("", "x", "x@y", "a@@b.com", "a b@example.com", "a\n@example.com", "a@-host.com", "a@host-.com", "a@host..com", "a@host.c_om").forEach {
            expect(!Validation.email(it),"email: reject malformed")
        }
        expect(!Validation.email("a".repeat(255)+"@example.com"),"email: length limit")
        expect(Validation.auth("x", "longpassword")==AuthIssue.INVALID_EMAIL,"auth: email validation")
        expect(Validation.auth("a@b.com", "short")==AuthIssue.SHORT_PASSWORD,"auth: length validation")
        expect(Validation.auth("a@b.com", "p".repeat(8))==null,"auth: eight-character lower boundary")
        expect(Validation.auth("a@b.com", "p".repeat(128))==null,"auth: 128-character upper boundary")
        expect(Validation.auth("a@b.com", "p".repeat(129))==AuthIssue.LONG_PASSWORD,"auth: reject 129-character password")
        expect(Validation.auth("a@b.com", "longpassword", "otherpassword")==AuthIssue.PASSWORD_MISMATCH,"auth: mismatch")
        expect(Validation.auth("a@b.com", "longpassword", "longpassword")==null,"auth: valid registration")
        expect(Validation.auth("a@b.com", "longpassword")==null,"auth: valid login")
        expect(Validation.httpsUrl("https://vpn-vip-hub.emergent.host"),"url: configured website")
        expect(Validation.httpsUrl("https://example.com/path?q=1#section"),"url: https path")
        expect(Validation.httpsUrl("HTTPS://example.com"), "url: scheme is case insensitive")
        expect(Validation.httpsUrl("https://example.com:65535"), "url: highest valid port")
        listOf("http://example.com", "javascript:alert(1)", "file:///etc/passwd", "intent://app",
            "https://user:pass@example.com", "https://example.com:0", "https://example.com:65536", "https://", "https://example.com\n", "not a url").forEach {
            expect(!Validation.httpsUrl(it),"url: reject unsafe input")
        }
        expect(Validation.telegramUrl("")==null,"telegram: no invented handle")
        expect(Validation.telegramUrl("@hello_support")=="https://t.me/hello_support","telegram: normalize handle")
        expect(Validation.telegramUrl("../someone")==null,"telegram: reject path injection")
        expect(Validation.telegramUrl("hello?start=abc")==null,"telegram: reject query injection")
        expect(Validation.duration(-1)=="00:00:00","timer: clamp negative")
        expect(Validation.duration(3661)=="01:01:01","timer: hours/minutes/seconds")
        expect(DistributionPolicy.canOpenPurchase("website"),"website variant: external website enabled")
        expect(DistributionPolicy.canOpenPurchase("rustore"),"rustore variant: external website enabled")
        expect(!DistributionPolicy.canOpenPurchase("googlePlay"),"play variant: no external purchase")
        expect(!DistributionPolicy.canOpenPurchase("unknown"),"unknown channel: fail closed")
        expect(DemoData.servers.map{it.id}.distinct().size==5,"five unique demo servers")
        expect(DemoData.servers.all{it.flagAsset=="flag_${it.id}"},"server: exact flag mapping")
        expect(DemoData.server("unknown").id=="nl","unknown saved server: fallback")
        expect(UserSettings().theme==ThemeMode.DARK,"default appearance")
        expect(UserSettings().copy(theme=ThemeMode.LIGHT).language==AppLanguage.RU,"settings copy preserves language")
        expect(DemoData.devices.count{it.current}==1,"single current demo device")
        val accounts:AccountGateway=PlaceholderAccountGateway()
        expect(accounts.login("demo@example.com","not-a-real-password") is GatewayResult.NotConfigured,"no fake login success")
        expect(accounts.register("demo@example.com","not-a-real-password") is GatewayResult.NotConfigured,"no fake registration success")
        expect(accounts.requestPasswordReset("demo@example.com") is GatewayResult.NotConfigured,"no fake reset email")
        expect(accounts.startSocialSignIn("Google") is GatewayResult.NotConfigured,"Google placeholder")
        expect(accounts.startSocialSignIn("Telegram") is GatewayResult.NotConfigured,"Telegram placeholder")
        val scope=CoroutineScope(SupervisorJob()+Dispatchers.Default)
        val engine=DemoVpnEngine(scope,connectDelayMillis=30,now={123456L})
        try {
            expect(engine.state.value.status==ConnectionStatus.DISCONNECTED,"initial disconnected")
            engine.connect("nl")
            expect(engine.state.value.status==ConnectionStatus.CONNECTING,"connecting state is immediate")
            val connected=withTimeout(2000){engine.state.first{it.status==ConnectionStatus.DEMO_CONNECTED}}
            expect(connected.serverId=="nl","demo result: selected country")
            expect(connected.startedAtMillis==123456L,"demo result: monotonic timestamp")
            expect(connected.status.name=="DEMO_CONNECTED","demo never claims protected")
            engine.disconnect()
            expect(engine.state.value==ConnectionState(),"disconnect clears state and timer")
            engine.connect("de");engine.disconnect();delay(100)
            expect(engine.state.value.status==ConnectionStatus.DISCONNECTED,"cancellation prevents late success")
            engine.connect("de");engine.connect("fi")
            val switched=withTimeout(2000){engine.state.first{it.status==ConnectionStatus.DEMO_CONNECTED}}
            expect(switched.serverId=="fi","latest connection wins")
            delay(70);expect(engine.state.value.serverId=="fi","superseded completion cannot overwrite selection")
            engine.connect("nl",DemoScenario.CONNECTION_ERROR)
            withTimeout(2000){engine.state.first{it.status==ConnectionStatus.ERROR}}
            expect(engine.state.value.startedAtMillis==null,"error has no connected timer")
            engine.connect("pl",DemoScenario.OFFLINE)
            expect(engine.state.value.status==ConnectionStatus.OFFLINE,"offline immediate")
            delay(70);expect(engine.state.value.status==ConnectionStatus.OFFLINE,"offline does not self-connect")
            expect(runCatching{engine.connect("invalid")}.isFailure,"reject unknown server")
            repeat(10){engine.connect("fr");engine.disconnect()}
            delay(100);expect(engine.state.value==ConnectionState(),"rapid taps remain disconnected")
        } finally {engine.disconnect();scope.cancel()}
        return assertions
    }
}
fun main()=runBlocking {
    val count=CoreChecks.runAll()
    println("PASS: $count assertions (pure Kotlin core; no Android runtime)")
}
