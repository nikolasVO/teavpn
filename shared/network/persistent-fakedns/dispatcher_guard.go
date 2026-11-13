// TeaVPN persistent FakeDNS conflict guard. SPDX-License-Identifier: MPL-2.0
package dispatcher

import (
	"bufio"
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"fmt"
	stdnet "net"
	"net/http"
	"os"
	"strings"
	"time"

	"github.com/xtls/xray-core/common/buf"
	"github.com/xtls/xray-core/common/net"
	"github.com/xtls/xray-core/common/session"
	"github.com/xtls/xray-core/core"
	"github.com/xtls/xray-core/features/dns"
	"golang.org/x/net/idna"
)

var errPersistentDestinationConflict = fmt.Errorf("persistent FakeDNS ambiguous or conflicting connection blocked")

func isPersistentFakeDestination(ctx context.Context, destination net.Destination) bool {
	if os.Getenv("TEAVPN_FAKEDNS_STATE_DIR") == "" {
		return false
	}
	feature := core.MustFromContext(ctx).GetFeature((*dns.FakeDNSEngine)(nil))
	engine, ok := feature.(dns.FakeDNSEngineRev0)
	return ok && engine.IsIPInIPPool(destination.Address)
}

func guardDomain(value string) (string, error) {
	if host, _, err := stdnet.SplitHostPort(value); err == nil {
		value = host
	}
	value, err := idna.Lookup.ToASCII(strings.TrimSuffix(strings.ToLower(value), "."))
	if err != nil || value == "" || len(value) > 253 || strings.ContainsAny(value, "/:@ []\\\t\r\n") {
		return "", errPersistentDestinationConflict
	}
	for _, label := range strings.Split(value, ".") {
		if len(label) < 1 || len(label) > 63 || label[0] == '-' || label[len(label)-1] == '-' {
			return "", errPersistentDestinationConflict
		}
		for _, c := range label {
			if !((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-') {
				return "", errPersistentDestinationConflict
			}
		}
	}
	return value, nil
}

func guardMandatory(domain string) (bool, error) {
	var names []string
	if err := json.Unmarshal([]byte(os.Getenv("TEAVPN_FAKEDNS_MANDATORY_DOMAINS")), &names); err != nil || len(names) < 1 || len(names) > 4096 {
		return false, errPersistentDestinationConflict
	}
	matched := false
	for _, name := range names {
		normalized, err := guardDomain(name)
		if err != nil || normalized != name {
			return false, errPersistentDestinationConflict
		}
		if domain == name || strings.HasSuffix(domain, "."+name) {
			matched = true
		}
	}
	return matched, nil
}

// TLS parsing examines all extensions rather than stopping at the first SNI.
// ECH (including GREASE), obsolete ESNI, absent/duplicate SNI, ambiguous ALPN,
// malformed or fragmented ClientHello beyond the bounded peek are rejected.
func guardClientHello(payload []byte) (domain string, multiplexed bool, needMore bool, err error) {
	if len(payload) < 5 {
		return "", false, true, nil
	}
	if payload[0] != 22 || payload[1] != 3 {
		return "", false, false, errPersistentDestinationConflict
	}
	length := int(binary.BigEndian.Uint16(payload[3:5]))
	if length > 32762 {
		return "", false, false, errPersistentDestinationConflict
	}
	if len(payload) < 5+length {
		return "", false, true, nil
	}
	data := payload[5 : 5+length]
	if len(data) < 4 || data[0] != 1 {
		return "", false, false, errPersistentDestinationConflict
	}
	handshakeLength := int(data[1])<<16 | int(data[2])<<8 | int(data[3])
	if handshakeLength != len(data)-4 {
		return "", false, false, errPersistentDestinationConflict
	}
	data = data[4:]
	if len(data) < 35 {
		return "", false, false, errPersistentDestinationConflict
	}
	data = data[34:]
	sessionLength := int(data[0])
	data = data[1:]
	if sessionLength > 32 || len(data) < sessionLength+2 {
		return "", false, false, errPersistentDestinationConflict
	}
	data = data[sessionLength:]
	cipherLength := int(binary.BigEndian.Uint16(data[:2]))
	data = data[2:]
	if cipherLength < 2 || cipherLength%2 != 0 || len(data) < cipherLength+1 {
		return "", false, false, errPersistentDestinationConflict
	}
	data = data[cipherLength:]
	compressionLength := int(data[0])
	data = data[1:]
	if compressionLength < 1 || len(data) < compressionLength+2 {
		return "", false, false, errPersistentDestinationConflict
	}
	data = data[compressionLength:]
	extensionLength := int(binary.BigEndian.Uint16(data[:2]))
	data = data[2:]
	if extensionLength != len(data) {
		return "", false, false, errPersistentDestinationConflict
	}
	seen := map[uint16]bool{}
	for len(data) > 0 {
		if len(data) < 4 {
			return "", false, false, errPersistentDestinationConflict
		}
		kind := binary.BigEndian.Uint16(data[:2])
		size := int(binary.BigEndian.Uint16(data[2:4]))
		data = data[4:]
		if len(data) < size || seen[kind] {
			return "", false, false, errPersistentDestinationConflict
		}
		seen[kind] = true
		extension := data[:size]
		data = data[size:]
		switch kind {
		case 0xfe0d, 0xffce:
			return "", false, false, errPersistentDestinationConflict
		case 0:
			if len(extension) < 5 || int(binary.BigEndian.Uint16(extension[:2])) != len(extension)-2 || extension[2] != 0 || int(binary.BigEndian.Uint16(extension[3:5])) != len(extension)-5 {
				return "", false, false, errPersistentDestinationConflict
			}
			domain, err = guardDomain(string(extension[5:]))
			if err != nil {
				return "", false, false, err
			}
		case 16:
			if len(extension) < 3 || int(binary.BigEndian.Uint16(extension[:2])) != len(extension)-2 {
				return "", false, false, errPersistentDestinationConflict
			}
			protocols := extension[2:]
			for len(protocols) > 0 {
				size := int(protocols[0])
				protocols = protocols[1:]
				if size < 1 || len(protocols) < size {
					return "", false, false, errPersistentDestinationConflict
				}
				name := string(protocols[:size])
				protocols = protocols[size:]
				if name != "http/1.1" {
					multiplexed = true
				}
			}
		}
	}
	if domain == "" {
		return "", false, false, errPersistentDestinationConflict
	}
	return domain, multiplexed, false, nil
}

// Return handled=false for ordinary DNS/control-plane/legacy destinations.
// In strict mode no sniffing configuration may bypass this check or overwrite
// a trusted destination. The result always carries the FakeDNS domain.
func persistentDestinationGuard(ctx context.Context, reader *cachedReader, network net.Network) (SniffResult, error, bool) {
	if os.Getenv("TEAVPN_FAKEDNS_STATE_DIR") == "" {
		return nil, nil, false
	}
	feature := core.MustFromContext(ctx).GetFeature((*dns.FakeDNSEngine)(nil))
	engine, ok := feature.(dns.FakeDNSEngineRev0)
	if !ok {
		return nil, nil, false
	}
	outbounds := session.OutboundsFromContext(ctx)
	if len(outbounds) == 0 {
		return nil, nil, false
	}
	destination := outbounds[len(outbounds)-1].Target
	if !engine.IsIPInIPPool(destination.Address) {
		return nil, nil, false
	}
	trusted := engine.GetDomainFromFakeDNS(destination.Address)
	if trusted == "" {
		return nil, errPersistentDestinationConflict, true
	}
	if os.Getenv("TEAVPN_FAKEDNS_SAFE_RU_ONLY") == "1" {
		return &fakeDNSSniffResult{domainName: trusted}, nil, true
	}
	mandatory, err := guardMandatory(trusted)
	if err != nil {
		return nil, err, true
	}
	// Mandatory connections already have a RU/BLOCK gateway route. Encrypted,
	// multiplexed, unknown or conflicting payload cannot move them to foreign.
	if mandatory {
		return &fakeDNSSniffResult{domainName: trusted}, nil, true
	}
	if network != net.Network_TCP {
		return nil, errPersistentDestinationConflict, true
	}
	payload := buf.NewWithSize(32767)
	defer payload.Release()
	deadline := time.Now().Add(200 * time.Millisecond)
	for time.Now().Before(deadline) {
		if err = reader.Cache(payload, time.Until(deadline)); err != nil {
			return nil, errPersistentDestinationConflict, true
		}
		data := payload.Bytes()
		if len(data) < 1 {
			continue
		}
		var observed string
		if data[0] == 22 {
			var multiplexed, more bool
			observed, multiplexed, more, err = guardClientHello(data)
			if more {
				continue
			}
			if err != nil || (multiplexed && !mandatory) {
				return nil, errPersistentDestinationConflict, true
			}
		} else {
			if !bytes.Contains(data, []byte("\r\n\r\n")) {
				if len(data) >= 32767 {
					return nil, errPersistentDestinationConflict, true
				}
				continue
			}
			request, parseErr := http.ReadRequest(bufio.NewReader(bytes.NewReader(data)))
			if parseErr != nil || request.ProtoMajor != 1 || request.Method == "CONNECT" || request.Header.Get("Upgrade") != "" {
				return nil, errPersistentDestinationConflict, true
			}
			observed, err = guardDomain(request.Host)
			if err != nil {
				return nil, errPersistentDestinationConflict, true
			}
		}
		if observed != trusted {
			return nil, errPersistentDestinationConflict, true
		}
		return &fakeDNSSniffResult{domainName: trusted}, nil, true
	}
	return nil, errPersistentDestinationConflict, true
}
