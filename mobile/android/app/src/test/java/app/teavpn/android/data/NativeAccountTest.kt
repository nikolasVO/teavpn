package app.teavpn.android.data

import kotlinx.coroutines.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant
import java.util.UUID

class NativeAccountTest {
    private val alpha = RouterAccount("fixture-native-token-alpha", "alpha@example.test")
    private val beta = RouterAccount("fixture-native-token-beta", "@TeaFather")
    private val snapshot = NativeSnapshot(NativeUser("user-alpha", "Tea User", alpha.email, null),
        NativeSubscription("active", "MAX", "2027-01-01T00:00:00Z", false, 1, 10, 1000),
        listOf(NativeProfile("profile-1", "MAX", "active", "2027-01-01T00:00:00Z")),
        listOf(NativeServer("NL", "Netherlands", "NL", "Netherlands", "", true)),
        listOf(NativeDevice("device-alpha", "Android", "android", null, true, true)), "2026-11-06T12:00:00Z", false)

    @Test fun pkceMatchesRFC7636KnownVector() {
        assertEquals("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", NativePkce.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"))
        val values = (0 until 50).map { NativePkce.verifier() }
        assertEquals(50, values.toSet().size)
        assertTrue(values.all { it.matches(Regex("[A-Za-z0-9_-]{43}")) })
    }
    @Test fun browserHandoffAllowsOnlyApprovedHTTPSOriginsAndOpaqueTelegramStart() {
        val path = "https://t.me/TeaVPNTestBot?startapp=mobile_mra_" + "a".repeat(24)
        assertEquals(path, NativePkce.browserUrl(path))
        assertEquals("https://vpntea.store/mobile-auth", NativePkce.browserUrl("https://vpntea.store/mobile-auth"))
        listOf("http://t.me/TeaVPNTestBot", "https://evil.example/steal", "https://vpntea.store@evil.example/x",
            "https://t.me/TeaVPNTestBot?token=secret", "https://t.me/TeaVPNTestBot?startapp=mobile_mra_" + "a".repeat(24) + "&device_code=secret",
            "https://t.me/TeaVPNTestBot/another?startapp=mobile_mra_" + "a".repeat(24)).forEach {
            try { NativePkce.browserUrl(it); fail("Unsafe browser handoff") } catch (_: IllegalArgumentException) { }
        }
    }
    @Test fun nativeEmailUsesDeviceSessionEndpointAndNoSecretsInURL() = runBlocking {
        val installation = UUID.randomUUID().toString()
        val transport = object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                assertEquals("POST", method); assertEquals("/api/mobile/v1/auth/email", path); assertNull(token)
                assertEquals(installation, body!!.getString("installation_id")); assertEquals("android", body.getString("platform"))
                assertEquals("fixture-password", body.getString("password"))
                return loginJSON(alpha)
            }
        }
        val result = HttpNativeAccountApi(installation, "Fixture Android", transport).login(alpha.email, "fixture-password")
        assertEquals(alpha, result.account); assertEquals("device-alpha", result.deviceId)
    }
    @Test fun googleHandoffKeepsProofsOutOfBrowserAndUsesItsOwnPollingEndpoint() = runBlocking {
        val id = "mga_" + "g".repeat(24); val url = "https://vpntea.store/app-login/$id"
        val proof = NativePkce.verifier(); var started = false
        val transport = object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                assertNull(token)
                return when (path) {
                    "/api/mobile/v1/auth/providers" -> JSONObject("""{"google":{"enabled":true}}""")
                    "/api/mobile/v1/auth/google/start" -> {
                        started = true; assertEquals(NativePkce.challenge(proof), body!!.getString("code_challenge"))
                        assertFalse(body.has("code_verifier")); assertEquals("android", body.getString("platform"))
                        JSONObject().put("request_id", id).put("device_code", "mdd_" + "d".repeat(43)).put("user_code", "ABCD-1234")
                            .put("verification_url", url).put("expires_at", Instant.now().plusSeconds(600).toString()).put("interval", 3).put("provider", "google")
                    }
                    "/api/mobile/v1/auth/google/poll" -> { assertEquals(proof, body!!.getString("code_verifier")); loginJSON(alpha).put("status", "approved") }
                    else -> error("Unexpected authentication endpoint")
                }
            }
        }
        val api = HttpNativeAccountApi(UUID.randomUUID().toString(), "Fixture Android", transport)
        assertTrue(api.providers().google)
        val pending = api.startGoogle(proof)
        assertTrue(started); assertEquals(NativeLoginProvider.GOOGLE, pending.provider); assertEquals(url, pending.verificationUrl)
        assertEquals(alpha, (api.pollGoogle(pending) as NativeTelegramPoll.Approved).login.account)
        for (invalid in listOf(url + "?device_code=secret", url + "#proof", url.replace("vpntea.store", "evil.test"), url + "/", "https://vpntea.store/app-login/mra_" + "g".repeat(24))) {
            try { NativePkce.googleBrowserUrl(invalid, id); fail("Untrusted browser URL") } catch (_: IllegalArgumentException) { }
        }
        try { api.pollTelegram(pending); fail("Provider mix-up") } catch (_: IllegalArgumentException) { }
    }
    @Test fun googleAvailabilityControlsLoginAndApprovalUsesSharedRouterSession() = runBlocking {
        val scope = scope(); val store = LoginStore(); val session = RouterController(RouterFake(), SessionStore(null), scope, Dispatchers.Unconfined)
        val api = FakeApi(); val controller = native(session, api, store, scope)
        controller.startGoogle(); assertEquals(0, api.googleStarts)
        api.googleEnabled = true; controller.refreshProviders(); assertTrue(controller.state.value.googleAvailable)
        api.googlePoll = { value ->
            assertEquals(NativeLoginProvider.GOOGLE, value.provider); assertEquals(value, store.saved)
            NativeTelegramPoll.Approved(NativeLogin(alpha, "google-device"))
        }
        controller.startGoogle()
        await { session.state.value.email == alpha.email && controller.state.value.snapshot != null }
        assertEquals(1, api.googleStarts); assertEquals(0, api.startCount); assertNull(store.saved)
        assertEquals(alpha.token, api.snapshotToken)
        scope.cancel()
    }
    @Test fun restoredGoogleIntentNeverPollsTelegramAndCancelRejectsLateApproval() = runBlocking {
        val scope = scope(); val gate = CompletableDeferred<Unit>(); val api = FakeApi()
        val saved = pending().copy(requestId = "mga_" + "g".repeat(24), verificationUrl = "https://vpntea.store/app-login/mga_" + "g".repeat(24), provider = NativeLoginProvider.GOOGLE)
        val store = LoginStore(saved); val sessionStore = SessionStore(null)
        api.pollBlock = { error("Google request reached Telegram") }
        api.googlePoll = { withContext(NonCancellable) { gate.await(); NativeTelegramPoll.Approved(NativeLogin(alpha, "google-device")) } }
        val session = RouterController(RouterFake(), sessionStore, scope, Dispatchers.Unconfined)
        val controller = native(session, api, store, scope)
        await { controller.state.value.telegramPending }; delay(10)
        assertEquals(NativeLoginProvider.GOOGLE, controller.state.value.loginProvider)
        controller.cancelTelegram(); gate.complete(Unit); delay(10)
        assertNull(sessionStore.saved); assertNull(store.saved); scope.cancel()
    }
    @Test fun uppercaseCountryConfigMatchesActualBackendContract() = runBlocking {
        var requests = 0
        val transport = object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                requests++; assertEquals("/api/mobile/v1/vpn/config", path); assertEquals(alpha.token, token)
                assertEquals("NL", body!!.getString("country")); assertEquals("profile-1", body.getString("profile_id"))
                return JSONObject("""{"country":"NL","profile_id":"profile-1","config":{"outbounds":[{"protocol":"vless"}]},"expires_at":"2026-11-06T12:15:00Z","refresh_after":300}""")
            }
        }
        val api = HttpNativeAccountApi(UUID.randomUUID().toString(), "Fixture Android", transport)
        val lease = api.config(alpha.token, "NL", "profile-1")
        assertEquals("vless", JSONObject(lease.configJson).getJSONArray("outbounds").getJSONObject(0).getString("protocol"))
        assertEquals("2026-11-06T12:15:00Z", lease.expiresAt); assertEquals(300, lease.refreshAfterSeconds)
        try { api.config(alpha.token, "nl", null); fail("Mismatched lowercase country") } catch (_: IllegalArgumentException) { }
        assertEquals(1, requests)
    }
    @Test fun telemetryUsesActualConnectedBooleanAndCurrentSessionBearer() = runBlocking {
        val transport = object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                assertEquals("/api/mobile/v1/devices/heartbeat", path); assertEquals(alpha.token, token)
                assertFalse(body!!.getBoolean("vpn_connected")); return JSONObject("{}")
            }
        }
        HttpNativeAccountApi(UUID.randomUUID().toString(), "Fixture", transport).heartbeat(alpha.token, false)
    }
    @Test fun sharedNativeLoginAuthorizesProfileConfigAndRoutersWithoutSecondLogin() = runBlocking {
        val scope = scope(); val sessionStore = SessionStore(null); val routerApi = RouterFake()
        val session = RouterController(routerApi, sessionStore, scope, Dispatchers.Unconfined)
        val api = FakeApi(); val controller = native(session, api, LoginStore(), scope)
        controller.login(alpha.email, "fixture-not-stored")
        await { controller.state.value.snapshot != null }
        assertEquals(alpha, sessionStore.saved!!.account)
        assertEquals(alpha.token, routerApi.lastToken)
        assertEquals(alpha.token, api.snapshotToken)
        controller.connectionConfig(); assertEquals(alpha.token, api.configToken)
        assertEquals("NL", controller.state.value.selectedCountry)
        assertFalse(controller.state.value.toString().contains(alpha.token))
        scope.cancel()
    }
    @Test fun staleProfile401CannotClearNewAccount() = runBlocking {
        val scope = scope(); val gate = CompletableDeferred<Unit>()
        val session = RouterController(RouterFake(), SessionStore(SavedRouterSession(alpha, null)), scope, Dispatchers.Unconfined)
        val api = FakeApi().apply { snapshotBlock = { token ->
            if (token == alpha.token) withContext(NonCancellable) { gate.await(); throw RouterApiException("UNAUTHORIZED") }
            else snapshot.copy(user = snapshot.user.copy(id = "user-beta", email = null, username = "TeaFather"))
        }; loginAccount = beta }
        val controller = native(session, api, LoginStore(), scope)
        controller.logout(); controller.login("beta@example.test", "fixture-password")
        await { controller.state.value.snapshot?.user?.id == "user-beta" }
        gate.complete(Unit); yield()
        assertEquals(beta.email, session.state.value.email)
        assertEquals("user-beta", controller.state.value.snapshot!!.user.id)
        scope.cancel()
    }
    @Test fun logoutCleanupUsesOldDeviceAndCannotSignOutNewSession() = runBlocking {
        val scope = scope(); val gate = CompletableDeferred<Unit>()
        val session = RouterController(RouterFake(), SessionStore(SavedRouterSession(alpha, null)), scope, Dispatchers.Unconfined)
        val api = FakeApi().apply { revokeBlock = { token, id ->
            assertEquals(alpha.token, token); assertEquals("device-alpha", id)
            withContext(NonCancellable) { gate.await(); throw RouterApiException("UNAUTHORIZED") }
        }; loginAccount = beta }
        val controller = native(session, api, LoginStore(), scope)
        await { controller.state.value.snapshot != null }
        controller.logout(); controller.login("beta@example.test", "fixture-password")
        await { session.state.value.email == beta.email }
        gate.complete(Unit); yield()
        assertEquals(beta.email, session.state.value.email)
        scope.cancel()
    }
    @Test fun telegramIntentPersistsBeforePollingAndApprovedTokenUsesSharedSession() = runBlocking {
        val scope = scope(); val pendingStore = LoginStore(); val session = RouterController(RouterFake(), SessionStore(null), scope, Dispatchers.Unconfined)
        val api = FakeApi().apply { pollBlock = { request ->
            assertEquals(request, pendingStore.saved)
            NativeTelegramPoll.Approved(NativeLogin(beta, "device-beta"))
        } }
        val controller = native(session, api, pendingStore, scope)
        controller.startTelegram()
        await { session.state.value.email == beta.email && pendingStore.saved == null && !controller.state.value.telegramPending }
        assertNull(pendingStore.saved)
        assertFalse(controller.state.value.telegramPending)
        assertTrue(api.verifier!!.matches(Regex("[A-Za-z0-9_-]{43}")))
        scope.cancel()
    }
    @Test fun logoutBeforeAccountSnapshotStillRevokesCapturedCurrentDevice() = runBlocking {
        val scope = scope(); val store = SessionStore(SavedRouterSession(alpha, null))
        val session = RouterController(RouterFake(), store, scope, Dispatchers.Unconfined)
        var snapshots = 0; val revoked = mutableListOf<Pair<String, String>>()
        val api = FakeApi().apply {
            snapshotBlock = { token ->
                assertEquals(alpha.token, token); snapshots++
                if (snapshots == 1) throw RouterApiException("NETWORK_ERROR") else snapshot
            }
            revokeBlock = { token, id -> revoked += token to id }
        }
        val controller = native(session, api, LoginStore(), scope)
        assertNull(controller.state.value.snapshot)
        controller.logout()
        assertNull(session.state.value.email); assertNull(store.saved)
        assertEquals(listOf(alpha.token to "device-alpha"), revoked)
        assertEquals(2, snapshots)
        scope.cancel()
    }
    @Test fun persistedTelegramApprovalResumesWithOriginalVerifierAfterRestart() = runBlocking {
        val scope = scope(); val pending = pending()
        val session = RouterController(RouterFake(), SessionStore(null), scope, Dispatchers.Unconfined)
        val api = FakeApi().apply { pollBlock = { request ->
            assertEquals(pending.verifier, request.verifier); assertEquals(pending.deviceCode, request.deviceCode)
            NativeTelegramPoll.Approved(NativeLogin(beta, "device-beta"))
        } }
        native(session, api, LoginStore(pending), scope)
        await { session.state.value.email == beta.email }
        assertEquals(0, api.startCount)
        scope.cancel()
    }
    @Test fun lostApprovalAcknowledgementRequiresFreshLoginWithoutFakeAccount() = runBlocking {
        val scope = scope(); val store = LoginStore(); val session = RouterController(RouterFake(), SessionStore(null), scope, Dispatchers.Unconfined)
        var polls = 0
        val api = FakeApi().apply { pollBlock = {
            polls++; throw RouterApiException(if (polls == 1) "NETWORK_ERROR" else "AUTH_EXPIRED")
        } }
        val controller = native(session, api, store, scope)
        controller.startTelegram()
        await { controller.state.value.issue == "NETWORK_ERROR" }
        assertNotNull(store.saved); assertNull(session.state.value.email)
        controller.resumeTelegram()
        await { controller.state.value.issue == "AUTH_EXPIRED" }
        assertNull(store.saved); assertNull(session.state.value.email)
        assertFalse(controller.state.value.telegramPending)
        scope.cancel()
    }
    @Test fun rateLimitedTelegramPollRetainsOriginalProof() = runBlocking {
        val scope = scope(); val store = LoginStore(); val session = RouterController(RouterFake(), SessionStore(null), scope, Dispatchers.Unconfined)
        val proofs = mutableListOf<String>()
        val api = FakeApi().apply { pollBlock = { request ->
            proofs += request.verifier
            if (proofs.size == 1) throw RouterApiException("RATE_LIMITED")
            NativeTelegramPoll.Approved(NativeLogin(beta, "device-beta"))
        } }
        val controller = native(session, api, store, scope)
        controller.startTelegram()
        await { session.state.value.email == beta.email }
        assertEquals(2, proofs.size); assertEquals(1, proofs.toSet().size)
        scope.cancel()
    }
    @Test fun cancelledUncancellableTelegramResponseCannotRestoreSession() = runBlocking {
        val scope = scope(); val gate = CompletableDeferred<Unit>()
        val session = RouterController(RouterFake(), SessionStore(null), scope, Dispatchers.Unconfined)
        val api = FakeApi().apply { pollBlock = {
            withContext(NonCancellable) { gate.await(); NativeTelegramPoll.Approved(NativeLogin(beta, "device-beta")) }
        } }
        val controller = native(session, api, LoginStore(), scope)
        controller.startTelegram(); await { controller.state.value.telegramPending }
        delay(5); controller.cancelTelegram(); gate.complete(Unit); delay(5)
        assertNull(session.state.value.email); assertFalse(controller.state.value.telegramPending)
        scope.cancel()
    }
    @Test fun accountSnapshotMissingFieldsCannotInventPaidSubscription() {
        try { HttpNativeAccountApi.parseSnapshot(JSONObject("{}")); fail("Invented account from missing fields") } catch (_: Exception) { }
    }
    @Test fun actualBackendServiceSerializationDecodesWithoutIndependentCountryAssumptions() {
        val text = javaClass.classLoader!!.getResourceAsStream("native-account-backend-fixture.json")!!.bufferedReader().use { it.readText() }
        val value = HttpNativeAccountApi.parseSnapshot(JSONObject(text))
        assertEquals("Synthetic Owner", value.user.name)
        assertEquals("Премиум 12 месяцев", value.subscription.planName)
        assertEquals(listOf("DE", "NL"), value.servers.map { it.countryCode })
        assertEquals(107374182400L, value.subscription.trafficLimitBytes)
        assertTrue(value.devices.single().current)
        assertFalse(value.requiresSessionUpgrade)
    }
    @Test fun serviceLeaseRenewalUsesFrozenAuthorityAndActualHeartbeat() = runBlocking {
        val api = FakeApi()
        val renewer = NativeVpnLeaseRenewer(NativeVpnLeaseRenewer.fingerprint(alpha.token), "NL", "profile-1", api, { alpha }, Dispatchers.Unconfined)
        val lease = renewer.renew()
        assertEquals("NL", lease.country); assertEquals("profile-1", lease.profileId)
        assertEquals(alpha.token, api.configToken); assertEquals(listOf(true), api.heartbeats)
    }
    @Test fun loggedOutOrReplacedTokenCannotRenewOldServiceLease() = runBlocking {
        val api = FakeApi()
        for (account in listOf(null, beta)) {
            val renewer = NativeVpnLeaseRenewer(NativeVpnLeaseRenewer.fingerprint(alpha.token), "NL", "profile-1", api, { account }, Dispatchers.Unconfined)
            try { renewer.renew(); fail("Old service authority renewed") } catch (error: RouterApiException) { assertEquals("SESSION_CHANGED", error.code) }
        }
        assertNull(api.configToken); assertTrue(api.heartbeats.isEmpty())
    }
    @Test fun logoutDuringServiceConfigRequestCannotRenewOrEraseNewSession() = runBlocking {
        val gate = CompletableDeferred<Unit>(); var current = alpha
        val api = FakeApi().apply { configBlock = { _, country, profile ->
            gate.await(); NativeVpnLease("{}", Instant.now().plusSeconds(900).toString(), 300, country, profile!!)
        } }
        val renewer = NativeVpnLeaseRenewer(NativeVpnLeaseRenewer.fingerprint(alpha.token), "NL", "profile-1", api, { current }, Dispatchers.Unconfined)
        val job = async { try { renewer.renew(); null } catch (error: RouterApiException) { error.code } }
        yield(); current = beta; gate.complete(Unit)
        assertEquals("SESSION_CHANGED", job.await()); assertEquals(beta, current); assertTrue(api.heartbeats.isEmpty())
    }
    @Test fun rejectedServiceRenewalPreservesNewCredentialsForForegroundUI() = runBlocking {
        val api = FakeApi().apply { configBlock = { _, _, _ -> throw RouterApiException("UNAUTHORIZED") } }
        val renewer = NativeVpnLeaseRenewer(NativeVpnLeaseRenewer.fingerprint(alpha.token), "NL", "profile-1", api, { alpha }, Dispatchers.Unconfined)
        try { renewer.renew(); fail("Revoked session renewed") } catch (error: RouterApiException) { assertEquals("UNAUTHORIZED", error.code) }
        assertTrue(api.heartbeats.isEmpty()) // The reader is read-only; only the service decides to stop.
    }
    @Test fun countrySelectionSurvivesRestartAndIsIsolatedByAccount() = runBlocking {
        val selections = object : NativeSelectionPersistence {
            val values = mutableMapOf<String, Pair<String?, String?>>()
            override fun read(account: String) = values[account] ?: (null to null)
            override fun write(account: String, country: String?, profile: String?) { values[account] = country to profile }
        }
        val api = FakeApi().apply { snapshotBlock = { snapshot.copy(servers = snapshot.servers + NativeServer("DE", "Germany", "DE", "Germany", "", true)) } }
        val firstScope = scope()
        val firstSession = RouterController(RouterFake(), SessionStore(SavedRouterSession(alpha, null)), firstScope, Dispatchers.Unconfined)
        val first = NativeAccountController(firstSession, api, LoginStore(), firstScope, Dispatchers.Unconfined, selectionStore = selections)
        await { first.state.value.snapshot != null }
        first.selectCountry("DE")
        assertEquals("DE", selections.read(alpha.email).first)
        firstScope.cancel()
        val secondScope = scope()
        val secondSession = RouterController(RouterFake(), SessionStore(SavedRouterSession(alpha, null)), secondScope, Dispatchers.Unconfined)
        val second = NativeAccountController(secondSession, api, LoginStore(), secondScope, Dispatchers.Unconfined, selectionStore = selections)
        await { second.state.value.snapshot != null }
        assertEquals("DE", second.state.value.selectedCountry)
        secondSession.logout()
        secondSession.adoptAccount(beta)
        await { second.state.value.snapshot != null }
        assertEquals("NL", second.state.value.selectedCountry)
        assertNull(selections.read(beta.email).first)
        secondScope.cancel()
    }
    private fun native(session: RouterController, api: FakeApi, store: LoginStore, scope: CoroutineScope) =
        NativeAccountController(session, api, store, scope, Dispatchers.Unconfined) { 1L }
    private fun scope() = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
    private suspend fun await(test: () -> Boolean) { withTimeout(3000) { while (!test()) delay(1) } }
    private fun pending() = NativePendingTelegram("mra_" + "a".repeat(24), "mdd_" + "b".repeat(43), NativePkce.verifier(),
        "https://t.me/TeaVPNTestBot?startapp=mobile_mra_" + "a".repeat(24), Instant.now().plusSeconds(300).toString(), 3, "1234-ABCD")
    private fun loginJSON(value: RouterAccount) = JSONObject().put("token", value.token).put("device_id", "device-alpha")
        .put("user", JSONObject().put("id", "user-alpha").put("name", "Tea User").put("email", value.email).put("username", JSONObject.NULL))
    private class SessionStore(var saved: SavedRouterSession?) : RouterSessionPersistence {
        override fun load() = saved
        override fun save(account: RouterAccount, pending: PendingRouterCommand?) { saved = SavedRouterSession(account, pending) }
        override fun clear() { saved = null }
    }
    private class LoginStore(var saved: NativePendingTelegram? = null) : NativeLoginPersistence {
        override fun load() = saved
        override fun save(pending: NativePendingTelegram) { saved = pending }
        override fun clear() { saved = null }
    }
    private class RouterFake : RouterAccountApi {
        var lastToken: String? = null
        override suspend fun login(email: String, password: String): RouterAccount = error("native login required")
        override suspend fun routers(token: String): List<AccountRouter> { lastToken = token; return emptyList() }
        override suspend fun router(token: String, id: String): AccountRouter = error("not needed")
        override suspend fun command(token: String, id: String, action: String, domain: String?, key: String): RouterCommand = error("not needed")
        override suspend fun commandStatus(token: String, id: String, commandId: String): RouterCommand = error("not needed")
    }
    private inner class FakeApi : NativeAccountApi {
        var googleEnabled = false
        var googleStarts = 0
        var googlePoll: suspend (NativePendingTelegram) -> NativeTelegramPoll = { NativeTelegramPoll.Pending(3) }
        override suspend fun providers() = NativeAuthProviders(googleEnabled)
        override suspend fun startGoogle(verifier: String): NativePendingTelegram {
            googleStarts++
            return pending().copy(requestId = "mga_" + "g".repeat(24), verificationUrl = "https://vpntea.store/app-login/mga_" + "g".repeat(24), verifier = verifier, provider = NativeLoginProvider.GOOGLE)
        }
        override suspend fun pollGoogle(pending: NativePendingTelegram) = googlePoll(pending)
        var loginAccount = alpha
        var snapshotToken: String? = null
        var configToken: String? = null
        var verifier: String? = null
        var startCount = 0
        val heartbeats = mutableListOf<Boolean>()
        var configBlock: (suspend (String, String, String?) -> NativeVpnLease)? = null
        var snapshotBlock: suspend (String) -> NativeSnapshot = { snapshot }
        var revokeBlock: suspend (String, String) -> Unit = { _, _ -> }
        var pollBlock: suspend (NativePendingTelegram) -> NativeTelegramPoll = { NativeTelegramPoll.Pending(3) }
        override suspend fun login(email: String, password: String) = NativeLogin(loginAccount, "device-alpha")
        override suspend fun snapshot(token: String): NativeSnapshot { snapshotToken = token; return snapshotBlock(token) }
        override suspend fun revoke(token: String, id: String) = revokeBlock(token, id)
        override suspend fun config(token: String, country: String, profileId: String?): NativeVpnLease {
            configToken = token
            return configBlock?.invoke(token, country, profileId) ?: NativeVpnLease("{}", Instant.now().plusSeconds(900).toString(), 300, country, profileId ?: "profile-1")
        }
        override suspend fun startTelegram(verifier: String): NativePendingTelegram { startCount++; this.verifier = verifier; return pending().copy(verifier = verifier) }
        override suspend fun pollTelegram(pending: NativePendingTelegram) = pollBlock(pending)
        override suspend fun heartbeat(token: String, connected: Boolean) { heartbeats += connected }
    }
}
