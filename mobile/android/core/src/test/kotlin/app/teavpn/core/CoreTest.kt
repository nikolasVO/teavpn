package app.teavpn.core
import app.teavpn.verification.CoreChecks
import kotlinx.coroutines.runBlocking
import org.junit.Test
import org.junit.Assert.assertTrue
class CoreTest {
    @Test fun validationAndDemoStateMachine()=runBlocking {
        assertTrue(CoreChecks.runAll() >= 50)
    }
}
