import XCTest
@testable import TeaCore

final class ConnectionTests: XCTestCase {
    func testInitialStateIsDisconnectedAndUnprotected() {
        let state = DemoConnectionMachine().snapshot
        XCTAssertEqual(state.phase, .disconnected)
        XCTAssertNil(state.serverID)
        XCTAssertNil(state.startedAt)
        XCTAssertFalse(state.isTrafficProtected)
    }
    func testBeginMovesToConnecting() throws {
        var engine = DemoConnectionMachine()
        XCTAssertNotNil(try engine.begin(serverID: "nl", scenario: .normal))
        XCTAssertEqual(engine.snapshot.phase, .connecting)
        XCTAssertEqual(engine.snapshot.serverID, "nl")
        XCTAssertFalse(engine.snapshot.isTrafficProtected)
    }
    func testCompletionOnlyActivatesDemo() throws {
        var engine = DemoConnectionMachine()
        let ticket = try XCTUnwrap(engine.begin(serverID: "de", scenario: .normal))
        let now = Date(timeIntervalSince1970: 1000)
        XCTAssertTrue(engine.complete(ticket: ticket, now: now))
        XCTAssertEqual(engine.snapshot.phase, .demoActive)
        XCTAssertEqual(engine.snapshot.startedAt, now)
        XCTAssertFalse(engine.snapshot.isTrafficProtected)
    }
    func testCancelInvalidatesPendingCompletion() throws {
        var engine = DemoConnectionMachine()
        let ticket = try XCTUnwrap(engine.begin(serverID: "fi", scenario: .normal))
        engine.disconnect()
        XCTAssertFalse(engine.complete(ticket: ticket, now: Date()))
        XCTAssertEqual(engine.snapshot.phase, .disconnected)
        XCTAssertNil(engine.snapshot.startedAt)
    }
    func testPreviousAttemptCannotCompleteNewAttempt() throws {
        var engine = DemoConnectionMachine()
        let first = try XCTUnwrap(engine.begin(serverID: "nl", scenario: .normal))
        let second = try XCTUnwrap(engine.begin(serverID: "pl", scenario: .normal))
        XCTAssertNotEqual(first, second)
        XCTAssertFalse(engine.complete(ticket: first, now: Date()))
        XCTAssertEqual(engine.snapshot.phase, .connecting)
        XCTAssertTrue(engine.complete(ticket: second, now: Date()))
        XCTAssertEqual(engine.snapshot.serverID, "pl")
    }
    func testDuplicateCompletionIsIgnored() throws {
        var engine = DemoConnectionMachine()
        let ticket = try XCTUnwrap(engine.begin(serverID: "fr", scenario: .normal))
        let first = Date(timeIntervalSince1970: 500)
        XCTAssertTrue(engine.complete(ticket: ticket, now: first))
        XCTAssertFalse(engine.complete(ticket: ticket, now: first.addingTimeInterval(50)))
        XCTAssertEqual(engine.snapshot.startedAt, first)
    }
    func testConnectionErrorNeverStartsTimer() throws {
        var engine = DemoConnectionMachine()
        let ticket = try XCTUnwrap(engine.begin(serverID: "nl", scenario: .connectionError))
        XCTAssertTrue(engine.complete(ticket: ticket, now: Date()))
        XCTAssertEqual(engine.snapshot.phase, .failed)
        XCTAssertNil(engine.snapshot.startedAt)
        XCTAssertFalse(engine.snapshot.isTrafficProtected)
    }
    func testOfflineCreatesNoPendingTicket() throws {
        var engine = DemoConnectionMachine()
        XCTAssertNil(try engine.begin(serverID: "de", scenario: .offline))
        XCTAssertEqual(engine.snapshot.phase, .offline)
        XCTAssertFalse(engine.complete(ticket: UUID(), now: Date()))
    }
    func testUnknownServerThrows() {
        var engine = DemoConnectionMachine()
        XCTAssertThrowsError(try engine.begin(serverID: "unknown", scenario: .normal)) { error in
            XCTAssertEqual(error as? ConnectionError, .unknownServer)
        }
        XCTAssertEqual(engine.snapshot.phase, .disconnected)
    }
    func testDisconnectIsIdempotent() {
        var engine = DemoConnectionMachine()
        engine.disconnect(); engine.disconnect()
        XCTAssertEqual(engine.snapshot, ConnectionSnapshot())
    }
    func testElapsedIsZeroOutsideDemo() {
        XCTAssertEqual(ConnectionSnapshot().elapsed(at: Date()), 0)
    }
    func testElapsedAndClockRollback() throws {
        var engine = DemoConnectionMachine()
        let ticket = try XCTUnwrap(engine.begin(serverID: "nl", scenario: .normal))
        let start = Date(timeIntervalSince1970: 300)
        engine.complete(ticket: ticket, now: start)
        XCTAssertEqual(engine.snapshot.elapsed(at: start.addingTimeInterval(125)), 125)
        XCTAssertEqual(engine.snapshot.elapsed(at: start.addingTimeInterval(-125)), 0)
    }
    func testTimerFormatting() {
        XCTAssertEqual(TimeDisplay.session(0), "00:00:00")
        XCTAssertEqual(TimeDisplay.session(3661), "01:01:01")
        XCTAssertEqual(TimeDisplay.session(-5), "00:00:00")
        XCTAssertEqual(TimeDisplay.session(.infinity), "00:00:00")
        XCTAssertEqual(TimeDisplay.session(.nan), "00:00:00")
        XCTAssertEqual(TimeDisplay.session(1e20), "99:59:59")
    }
    func testRandomizedSequencesNeverBecomeProtected() throws {
        var engine = DemoConnectionMachine()
        var old: UUID? = nil
        for i in 0..<500 {
            let scenario: DemoScenario = i % 7 == 0 ? .offline : (i % 5 == 0 ? .connectionError : .normal)
            let ticket = try engine.begin(serverID: DemoData.servers[i % 5].id, scenario: scenario)
            if let old { XCTAssertFalse(engine.complete(ticket: old, now: Date())) }
            if i % 3 == 0 { engine.disconnect() }
            if let ticket { _ = engine.complete(ticket: ticket, now: Date()) }
            XCTAssertFalse(engine.snapshot.isTrafficProtected)
            old = ticket
        }
    }
}
