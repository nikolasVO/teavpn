package app.teavpn.android.data

import kotlinx.coroutines.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class RouterAccountTest {
    private val router = AccountRouter("rd23-1", "Home", "RD23", true, true, false, false, "nl", emptyList(), "2026-11-06T12:00:00Z")
    private val alpha = RouterAccount("test-account-token-alpha", "alpha@example.test")
    private val beta = RouterAccount("test-account-token-beta", "beta@example.test")

    @Test fun domainRulesApplyToHostAndRejectUnsafeInput() {
        assertEquals("example.com", RouterDomain.normalize(" HTTPS://Example.COM/news?q=1 "))
        assertEquals("xn--e1afmkfd.xn--p1ai", RouterDomain.normalize("пример.рф"))
        listOf("127.0.0.1", "localhost", "*.example.com", "example.com/a", "example.com:80", "http://user@example.com", "https://example.com:443").forEach {
            try { RouterDomain.normalize(it); fail("Accepted unsafe input") } catch (_: IllegalArgumentException) { }
        }
    }
    @Test fun apiUsesOwnerPathsAndStableIdempotency() = runBlocking {
        val calls = mutableListOf<Pair<String, JSONObject?>>()
        val api = RouterApi(object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                calls += path to body
                assertEquals(alpha.token, token)
                return JSONObject("""{"command":{"id":"job-1","action":"bypass_add","status":"queued","error_code":null}}""")
            }
        })
        val key = UUID.randomUUID().toString()
        val result = api.command(alpha.token, "rd23-1", "bypass_add", "EXAMPLE.com", key)
        assertFalse(result.terminal)
        assertEquals("/api/router/v1/account/routers/rd23-1/commands", calls.single().first)
        assertEquals("example.com", calls.single().second!!.getJSONObject("parameters").getString("domain"))
        assertEquals(key, calls.single().second!!.getString("idempotency_key"))
        try { api.router(alpha.token, "../admin"); fail("Unsafe route") } catch (_: IllegalArgumentException) { }
    }
    @Test fun lanUsesOwnerCommandWithoutParametersAndParsesObservedNetworks() = runBlocking {
        val api = RouterApi(object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                assertEquals("/api/router/v1/account/routers/rd23-1/commands", path)
                assertEquals("lan_vpn_enable", body!!.getString("action"))
                assertEquals(0, body.getJSONObject("parameters").length())
                return JSONObject("""{"command":{"id":"lan-job","action":"lan_vpn_enable","status":"queued"}}""")
            }
        })
        api.command(alpha.token, "rd23-1", "lan_vpn_enable", null, UUID.randomUUID().toString())
        val json = JSONObject("""{"id":"rd23-1","name":"Home","model":"RD23","online":true,"management_available":true,"enabled":false,"connected":false,"bypass_domains":[],"networks":{"split_configured":true,"ssid_2g":"tea_2.4","ssid_5g":"tea_5","ssid_vpn":"teavpn_5","lan_vpn":false},"can_set_lan_vpn":true}""")
        val parsed = RouterApi.parseRouter(json)
        assertTrue(parsed.canSetLanVpn)
        assertEquals(false, parsed.networks!!.lanVpn)
        assertEquals("teavpn_5", parsed.networks!!.ssidVpn)
        json.remove("networks"); json.remove("can_set_lan_vpn")
        assertNull(RouterApi.parseRouter(json).networks)
        assertFalse(RouterApi.parseRouter(json).canSetLanVpn)
    }
    @Test fun terminalOutcomesRemainDistinct() {
        listOf("succeeded", "failed", "unknown", "expired", "cancelled").forEach {
            val value = RouterApi.parseCommand(JSONObject().put("id", "one").put("action", "vpn_enable").put("status", it))
            assertEquals(it, value.status); assertTrue(value.terminal)
        }
        try { RouterApi.parseCommand(JSONObject().put("id", "one").put("action", "vpn_enable").put("status", "made_up")); fail("Unknown status") }
        catch (_: IllegalArgumentException) { }
    }
    @Test fun transportNeverFollowsCredentialRedirectsOrDisplaysServerBody() = runBlocking {
        val response = FakeConnection(302, "secret backend debug body")
        val api = HttpsRouterTransport { url ->
            assertEquals("https://teavpn.cc/api/test", url.toString()); response
        }
        try { api.request("GET", "/api/test", alpha.token); fail("Followed redirect") }
        catch (error: RouterApiException) { assertEquals("SERVER_UNAVAILABLE", error.code); assertFalse(error.message!!.contains("secret")) }
        assertFalse(response.instanceFollowRedirects)
        assertEquals("Bearer ${alpha.token}", response.getRequestProperty("Authorization"))
        assertEquals(10_000, response.connectTimeout); assertEquals(15_000, response.readTimeout)
        assertTrue(response.closed)
        assertFalse(response.streamRead)
    }
    @Test fun transportBoundsUntrustedJsonResponses() = runBlocking {
        val response = FakeConnection(200, "x".repeat(1_048_577))
        try { HttpsRouterTransport { response }.request("GET", "/api/test", null); fail("Unbounded response") }
        catch (error: RouterApiException) { assertEquals("INVALID_RESPONSE", error.code) }
        assertTrue(response.closed)
    }
    @Test fun toggleWaitsForRealReceiptAndObservedState() = runBlocking {
        val completion = CompletableDeferred<Unit>()
        val fake = FakeApi().apply { statusBlock = { completion.await(); current = router.copy(enabled = true, connected = true); command("succeeded") } }
        val store = MemoryStore(SavedRouterSession(alpha, null))
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.change("vpn_enable")
        assertFalse(controller.state.value.selected!!.enabled)
        assertFalse(controller.state.value.canChange)
        assertNotNull(store.saved!!.pending)
        completion.complete(Unit)
        await { controller.state.value.pending == null }
        assertTrue(controller.state.value.selected!!.enabled)
        assertEquals("COMMAND_SUCCEEDED", controller.state.value.message)
        assertNull(store.saved!!.pending)
        scope.cancel()
    }
    @Test fun lostPostResponseReusesSameKeyWithoutFalseSuccess() = runBlocking {
        val fake = FakeApi().apply { current = router.copy(enabled = true); failFirstPost = true; postStatus = "succeeded" }
        val store = MemoryStore(SavedRouterSession(alpha, null))
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.change("vpn_enable")
        assertNotNull(controller.state.value.pending)
        assertEquals("NETWORK_ERROR", controller.state.value.message)
        assertFalse(controller.state.value.canChange)
        controller.refresh()
        assertEquals(2, fake.keys.size)
        assertEquals(fake.keys[0], fake.keys[1])
        assertNull(controller.state.value.pending)
        scope.cancel()
    }
    @Test fun failedJournalNeverSendsWriteEvenOnRefresh() = runBlocking {
        val fake = FakeApi()
        val store = object : MemoryStore(SavedRouterSession(alpha, null)) {
            override fun save(account: RouterAccount, pending: PendingRouterCommand?) { throw IOException("fixture disk unavailable") }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.change("vpn_enable")
        controller.refresh()
        assertTrue(fake.keys.isEmpty())
        assertNotNull(controller.state.value.pending)
        scope.cancel()
    }
    @Test fun rateLimitedReplayKeepsLostAcknowledgementKeyUntilResolved() = runBlocking {
        val fake = FakeApi().apply { current = router.copy(enabled = true); failFirstPost = true; rateLimitSecondPost = true; postStatus = "succeeded" }
        val store = MemoryStore(SavedRouterSession(alpha, null))
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.change("vpn_enable") // The server may have accepted the command before the response was lost.
        val originalKey = store.saved!!.pending!!.key
        controller.refresh() // A busy account can rate-limit even a replay of the accepted command.
        assertEquals("RATE_LIMITED", controller.state.value.message)
        assertEquals(originalKey, controller.state.value.pending!!.key)
        assertEquals(originalKey, store.saved!!.pending!!.key)
        assertFalse(controller.state.value.canChange)
        controller.refresh()
        assertEquals(3, fake.keys.size)
        assertEquals(setOf(originalKey), fake.keys.toSet())
        assertNull(controller.state.value.pending)
        scope.cancel()
    }
    @Test fun unknownOutcomeLocksControlsUntilExplicitObservation() = runBlocking {
        val fake = FakeApi().apply { postStatus = "unknown" }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, MemoryStore(SavedRouterSession(alpha, null)), scope)
        controller.change("vpn_disable")
        assertEquals("OUTCOME_UNKNOWN", controller.state.value.message)
        assertFalse(controller.state.value.canChange)
        controller.change("vpn_enable")
        assertEquals(1, fake.keys.size)
        controller.acknowledgeUnknown()
        assertTrue(controller.state.value.canChange)
        assertEquals(1, fake.keys.size)
        scope.cancel()
    }
    @Test fun processRestartReconcilesSavedCommandWithoutResubmitting() = runBlocking {
        val pending = PendingRouterCommand(router.id, "vpn_enable", null, UUID.randomUUID().toString(), "job-1")
        val fake = FakeApi().apply { current = router.copy(enabled = true); statusBlock = { command("succeeded") } }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, MemoryStore(SavedRouterSession(alpha, pending)), scope)
        assertTrue(fake.keys.isEmpty())
        assertEquals("COMMAND_SUCCEEDED", controller.state.value.message)
        scope.cancel()
    }
    @Test fun pendingPollHasBoundedWaitAndResumesSameReceipt() = runBlocking {
        val fake = FakeApi()
        val store = MemoryStore(SavedRouterSession(alpha, null))
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = RouterController(fake, store, scope, Dispatchers.Unconfined, 1, 15)
        controller.change("vpn_enable")
        await { !controller.state.value.busy }
        assertEquals("COMMAND_PENDING", controller.state.value.message)
        assertFalse(controller.state.value.canChange)
        assertNotNull(store.saved!!.pending!!.id)
        fake.statusBlock = { fake.current = router.copy(enabled = true); command("succeeded") }
        controller.refresh()
        assertEquals(1, fake.keys.size)
        assertNull(controller.state.value.pending)
        scope.cancel()
    }
    @Test fun staleUncancellableLoginCannotRestoreLoggedOutCredentials() = runBlocking {
        val gate = CompletableDeferred<Unit>()
        val fake = FakeApi().apply { loginBlock = { email ->
            if (email == alpha.email) withContext(NonCancellable) { gate.await(); alpha } else beta
        } }
        val store = MemoryStore(null)
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.login(alpha.email, "fixture-password")
        controller.logout()
        controller.login(beta.email, "fixture-password")
        gate.complete(Unit)
        yield()
        assertEquals(beta.email, controller.state.value.email)
        assertEquals(beta, store.saved!!.account)
        scope.cancel()
    }
    @Test fun staleUnauthorizedRequestCannotSignOutNewAccount() = runBlocking {
        val gate = CompletableDeferred<Unit>()
        val fake = FakeApi().apply { listBlock = { token ->
            if (token == alpha.token) withContext(NonCancellable) { gate.await(); throw RouterApiException("UNAUTHORIZED") }
            else listOf(router)
        } }
        val store = MemoryStore(SavedRouterSession(alpha, null))
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.logout()
        controller.login(beta.email, "fixture-password")
        gate.complete(Unit)
        yield()
        assertEquals(beta.email, controller.state.value.email)
        assertEquals(beta, store.saved!!.account)
        assertFalse(controller.state.value.initializing)
        scope.cancel()
    }
    @Test fun logoutClearCannotBeCancelledByImmediateLogin() = runBlocking {
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val store = object : MemoryStore(null) {
            override fun clear() { entered.countDown(); check(release.await(3, TimeUnit.SECONDS)); super.clear() }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = RouterController(FakeApi(), store, scope, Dispatchers.Default, 1, 100)
        await { !controller.state.value.initializing }
        controller.login(alpha.email, "fixture-password")
        await { !controller.state.value.busy }
        controller.logout()
        assertTrue(entered.await(3, TimeUnit.SECONDS))
        controller.login(beta.email, "fixture-password")
        assertTrue(controller.state.value.initializing)
        release.countDown()
        await { !controller.state.value.initializing }
        assertNull(store.saved)
        assertNull(controller.state.value.email)
        scope.cancel()
    }
    @Test fun offlineOrUnmanagedRouterCannotQueueChanges() = runBlocking {
        val fake = FakeApi().apply { current = router.copy(online = false) }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, MemoryStore(SavedRouterSession(alpha, null)), scope)
        controller.change("vpn_enable")
        assertTrue(fake.keys.isEmpty())
        fake.current = router.copy(managementAvailable = false)
        controller.refresh(); controller.change("bypass_add", "example.com")
        assertTrue(fake.keys.isEmpty())
        fake.current = router.copy(observedAt = null)
        controller.refresh(); controller.change("vpn_enable")
        assertFalse(controller.state.value.canChange)
        assertTrue(fake.keys.isEmpty())
        scope.cancel()
    }
    @Test fun countryCommandKeepsObservedSelectionUntilDeviceAcknowledges() = runBlocking {
        val receipt = CompletableDeferred<Unit>()
        val fake = FakeApi().apply {
            current = router.copy(country = "NL", canSetCountry = true,
                countries = listOf(RouterCountry("NL", "Netherlands"), RouterCountry("DE", "Germany")))
            statusBlock = { receipt.await(); current = current.copy(country = "DE"); command("succeeded") }
        }
        val store = MemoryStore(SavedRouterSession(alpha, null))
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, store, scope)
        controller.changeCountry("DE")
        assertEquals("NL", controller.state.value.selected!!.country)
        assertEquals("DE", store.saved!!.pending!!.country)
        assertEquals("set_country", store.saved!!.pending!!.action)
        assertFalse(controller.state.value.canChange)
        receipt.complete(Unit)
        await { controller.state.value.pending == null }
        assertEquals("DE", controller.state.value.selected!!.country)
        assertEquals("COMMAND_SUCCEEDED", controller.state.value.message)
        assertNull(store.saved!!.pending)
        scope.cancel()
    }
    @Test fun successfulReceiptWithoutMatchingObservationNeverClaimsSuccess() = runBlocking {
        val fake = FakeApi().apply { postStatus = "succeeded" }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, MemoryStore(SavedRouterSession(alpha, null)), scope)
        controller.change("vpn_enable")
        assertEquals("unknown", controller.state.value.commandStatus)
        assertEquals("OUTCOME_UNKNOWN", controller.state.value.message)
        assertNotNull(controller.state.value.pending)
        assertFalse(controller.state.value.selected!!.enabled)
        assertFalse(controller.state.value.canChange)
        scope.cancel()
    }
    @Test fun bypassSavedAcknowledgementRequiresReportedDomain() = runBlocking {
        val receipt = CompletableDeferred<Unit>()
        val fake = FakeApi().apply {
            statusBlock = { receipt.await(); current = current.copy(bypassDomains = listOf("example.com")); command("succeeded") }
        }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        val controller = controller(fake, MemoryStore(SavedRouterSession(alpha, null)), scope)
        controller.change("bypass_add", "example.com")
        assertTrue(controller.state.value.selected!!.bypassDomains.isEmpty())
        receipt.complete(Unit)
        await { controller.state.value.pending == null }
        assertEquals(listOf("example.com"), controller.state.value.selected!!.bypassDomains)
        assertEquals("COMMAND_SUCCEEDED", controller.state.value.message)
        scope.cancel()
    }
    @Test fun countryApiUsesOwnerEndpointAndUppercaseBackendContract() = runBlocking {
        var sent: JSONObject? = null
        val api = RouterApi(object : RouterTransport {
            override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject {
                assertEquals("POST", method)
                assertEquals("/api/router/v1/account/routers/rd23-1/commands", path)
                assertEquals(alpha.token, token)
                sent = body
                return JSONObject("""{"command":{"id":"job-1","action":"set_country","status":"queued","error_code":null}}""")
            }
        })
        val key = UUID.randomUUID().toString()
        api.setCountry(alpha.token, "rd23-1", "DE", key)
        assertEquals("set_country", sent!!.getString("action"))
        assertEquals("DE", sent!!.getJSONObject("parameters").getString("country"))
        assertEquals(key, sent!!.getString("idempotency_key"))
    }
    private fun controller(api: FakeApi, store: RouterSessionPersistence, scope: CoroutineScope) = RouterController(api, store, scope, Dispatchers.Unconfined, 1, 2000)
    private suspend fun await(test: () -> Boolean) { withTimeout(4000) { while (!test()) delay(1) } }
    private fun command(status: String) = RouterCommand("job-1", "vpn_enable", status, null)
    private open class MemoryStore(var saved: SavedRouterSession?) : RouterSessionPersistence {
        override fun load() = saved
        override fun save(account: RouterAccount, pending: PendingRouterCommand?) { saved = SavedRouterSession(account, pending) }
        override fun clear() { saved = null }
    }
    private inner class FakeApi : RouterAccountApi {
        var current = router
        val keys = mutableListOf<String>()
        var failFirstPost = false
        var rateLimitSecondPost = false
        var postStatus = "queued"
        var statusBlock: suspend () -> RouterCommand = { command(postStatus) }
        var listBlock: (suspend (String) -> List<AccountRouter>)? = null
        var loginBlock: suspend (String) -> RouterAccount = { if (it == beta.email) beta else alpha }
        override suspend fun login(email: String, password: String) = loginBlock(email)
        override suspend fun routers(token: String) = listBlock?.invoke(token) ?: listOf(current)
        override suspend fun router(token: String, id: String) = current
        override suspend fun command(token: String, id: String, action: String, domain: String?, key: String): RouterCommand {
            keys += key
            if (failFirstPost && keys.size == 1) throw IOException("fixture lost response")
            if (rateLimitSecondPost && keys.size == 2) throw RouterApiException("RATE_LIMITED")
            return command(postStatus)
        }
        override suspend fun setCountry(token: String, id: String, country: String, key: String) =
            command(token, id, "set_country", null, key)
        override suspend fun commandStatus(token: String, id: String, commandId: String) = statusBlock()
    }
    private class FakeConnection(private val status: Int, private val body: String) : HttpURLConnection(URL("https://teavpn.cc/api/test")) {
        var closed = false
        var streamRead = false
        override fun disconnect() { closed = true }
        override fun usingProxy() = false
        override fun connect() {}
        override fun getResponseCode() = status
        override fun getContentLengthLong() = -1L
        override fun getInputStream(): ByteArrayInputStream { streamRead = true; return ByteArrayInputStream(body.toByteArray()) }
        override fun getOutputStream() = ByteArrayOutputStream()
    }
}
