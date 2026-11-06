package app.teavpn.android.data

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.security.KeyStore
import java.util.UUID

/** Real Android Keystore tests. They use their own key and preference file, never the user's session. */
@RunWith(AndroidJUnit4::class)
class RouterSessionPersistenceTest {
    @Test fun accountAndPendingReceiptAreEncryptedAndClearDeletesKey() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val name = "router-crypto-test-${UUID.randomUUID()}"
        val alias = "app.teavpn.test.$name"
        val store = RouterSessionStore(context, name, alias)
        val account = RouterAccount("fixture-token-never-a-live-credential", "fixture@example.test")
        val pending = PendingRouterCommand("router-1", "bypass_add", "example.com", UUID.randomUUID().toString(), "job-1")
        try {
            store.save(account, pending)
            val raw = context.getSharedPreferences(name, Context.MODE_PRIVATE).getString("session", "")!!
            assertFalse(raw.contains(account.token)); assertFalse(raw.contains(account.email)); assertFalse(raw.contains("example.com"))
            val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            assertNull(keys.getKey(alias, null).encoded)
            assertEquals(SavedRouterSession(account, pending), RouterSessionStore(context, name, alias).load())
            store.clear()
            assertNull(store.load()); assertFalse(keys.containsAlias(alias))
        } finally { store.clear(); context.deleteSharedPreferences(name) }
    }
    @Test fun alteredCiphertextCannotRestoreSession() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val name = "router-crypto-test-${UUID.randomUUID()}"
        val alias = "app.teavpn.test.$name"
        val store = RouterSessionStore(context, name, alias)
        try {
            store.save(RouterAccount("fixture-token-never-a-live-credential", "fixture@example.test"))
            context.getSharedPreferences(name, Context.MODE_PRIVATE).edit().putString("session", "invalid:ciphertext").commit()
            assertNull(store.load())
            assertFalse(context.getSharedPreferences(name, Context.MODE_PRIVATE).contains("session"))
        } finally { store.clear(); context.deleteSharedPreferences(name) }
    }
}
