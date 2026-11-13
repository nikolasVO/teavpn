package dispatcher

import "testing"

func guardTestHello(name string, protocols []string, ech bool) []byte {
	extensions := []byte{}
	add := func(kind uint16, data []byte) {
		extensions = append(extensions, byte(kind>>8), byte(kind), byte(len(data)>>8), byte(len(data)))
		extensions = append(extensions, data...)
	}
	serverName := append([]byte{0, byte(len(name) + 3), 0, 0, byte(len(name))}, []byte(name)...)
	add(0, serverName)
	if len(protocols) > 0 {
		list := []byte{}
		for _, name := range protocols {
			list = append(list, byte(len(name)))
			list = append(list, []byte(name)...)
		}
		add(16, append([]byte{byte(len(list) >> 8), byte(len(list))}, list...))
	}
	if ech {
		add(0xfe0d, []byte{0})
	}
	body := make([]byte, 34)
	body[0] = 3
	body[1] = 3
	body = append(body, 0, 0, 2, 0x13, 1, 1, 0, byte(len(extensions)>>8), byte(len(extensions)))
	body = append(body, extensions...)
	handshake := append([]byte{1, byte(len(body) >> 16), byte(len(body) >> 8), byte(len(body))}, body...)
	return append([]byte{22, 3, 1, byte(len(handshake) >> 8), byte(len(handshake))}, handshake...)
}

func TestPersistentTLSGuardExaminesAllExtensions(t *testing.T) {
	for _, test := range []struct {
		name          string
		protocols     []string
		ech           bool
		wantName      string
		wantMultiplex bool
		wantErr       bool
	}{
		{"HTTP1", []string{"http/1.1"}, false, "foreign.example", false, false},
		{"HTTP2", []string{"h2", "http/1.1"}, false, "foreign.example", true, false},
		{"HTTP3", []string{"h3"}, false, "foreign.example", true, false},
		{"ECH-after-valid-SNI", []string{"http/1.1"}, true, "", false, true},
		{"no-ALPN", nil, false, "foreign.example", false, false},
	} {
		t.Run(test.name, func(t *testing.T) {
			name, multiplex, more, err := guardClientHello(guardTestHello("foreign.example", test.protocols, test.ech))
			if name != test.wantName || multiplex != test.wantMultiplex || more || (err != nil) != test.wantErr {
				t.Fatalf("got %q multiplex=%v more=%v err=%v", name, multiplex, more, err)
			}
		})
	}
	payload := guardTestHello("foreign.example", []string{"http/1.1"}, false)
	if _, _, more, _ := guardClientHello(payload[:len(payload)-1]); !more {
		t.Fatal("fragmented record accepted")
	}
	payload[3] = 0xff
	payload[4] = 0xff
	if _, _, _, err := guardClientHello(payload); err == nil {
		t.Fatal("unbounded record accepted")
	}
	if _, _, _, err := guardClientHello([]byte("notTLS")); err == nil {
		t.Fatal("unknown payload accepted")
	}
}

func TestPersistentMandatoryLabelBoundary(t *testing.T) {
	t.Setenv("TEAVPN_FAKEDNS_MANDATORY_DOMAINS", `["ozon.ru"]`)
	for _, name := range []string{"ozon.ru", "api.ozon.ru"} {
		mandatory, err := guardMandatory(name)
		if err != nil || !mandatory {
			t.Fatal(name)
		}
	}
	for _, name := range []string{"evilozon.ru", "ozon.ru.evil"} {
		mandatory, err := guardMandatory(name)
		if err != nil || mandatory {
			t.Fatal(name)
		}
	}
	t.Setenv("TEAVPN_FAKEDNS_MANDATORY_DOMAINS", `["OZON.RU"]`)
	if _, err := guardMandatory("ozon.ru"); err == nil {
		t.Fatal("unnormalized policy accepted")
	}
}
