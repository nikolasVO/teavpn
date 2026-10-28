"""
VPN Certificate Provisioner
Connects to VPN servers via SSH and generates OpenVPN client certificates
"""

import subprocess
import os
import logging
from typing import Optional, Tuple
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# Server configurations - encrypted passwords should be stored securely
VPN_SERVERS = {
    "KZ-1": {
        "host": "93.188.206.85",
        "ssh_user": "root",
        "ssh_password": os.environ.get("VPN_SERVER_KZ1_PASSWORD", ""),
        "ssh_port": 22,
        "easyrsa_bin": "/usr/share/easy-rsa/easyrsa",
        "easyrsa_pki": "/etc/openvpn/easyrsa3/pki",
        "keys_path": "/etc/openvpn/server/keys",
        "server_conf": "/etc/openvpn/server/vpn-tcp.conf",
        "ca_cert_path": "/etc/openvpn/easyrsa3/pki/ca.crt",
        "server_host": "vpntea.store",
        "server_port": 50080,
        "protocol": "tcp"
    },
    "DE-1": {
        "host": "91.217.149.223",
        "ssh_user": "root",
        "ssh_password": os.environ.get("VPN_SERVER_DE1_PASSWORD", ""),
        "ssh_port": 22,
        "easyrsa_bin": "/usr/share/easy-rsa/easyrsa",
        "easyrsa_pki": "/etc/openvpn/easyrsa3/pki",
        "keys_path": "/etc/openvpn/server/keys",
        "server_conf": "/etc/openvpn/server/vpn-udp.conf",
        "ca_cert_path": "/etc/openvpn/server/keys/ca.crt",
        "server_host": "91.217.149.223",
        "server_port": 50080,
        "protocol": "udp"
    }
}


def run_ssh_command(server_config: dict, command: str, timeout: int = 120) -> Tuple[bool, str]:
    """Run SSH command on VPN server with extended timeout"""
    try:
        full_cmd = [
            "sshpass", "-e",
            "ssh",
            "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=60",
            "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3",
            "-o", "TCPKeepAlive=yes",
            "-p", str(server_config["ssh_port"]),
            f"{server_config['ssh_user']}@{server_config['host']}",
            command
        ]

        result = subprocess.run(
            full_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=dict(os.environ, SSHPASS=server_config["ssh_password"])
        )

        if result.returncode == 0:
            return True, result.stdout
        else:
            logger.error(f"SSH command failed: {result.stderr}")
            return False, result.stderr

    except subprocess.TimeoutExpired:
        logger.error(f"SSH command timed out after {timeout}s")
        return False, f"Command timed out after {timeout}s"
    except Exception as e:
        logger.error(f"SSH error: {e}")
        return False, str(e)


def generate_client_certificate(server_id: str, client_name: str, max_retries: int = 3) -> Tuple[bool, Optional[str]]:
    """
    Generate a new client certificate on the VPN server
    Returns: (success, ovpn_config_content)
    """
    if server_id not in VPN_SERVERS:
        logger.error(f"Unknown server: {server_id}")
        return False, None

    server = VPN_SERVERS[server_id]

    if not server.get("ssh_password"):
        logger.error(f"No SSH password configured for {server_id}")
        return False, None

    easyrsa_bin = server["easyrsa_bin"]
    easyrsa_pki = server["easyrsa_pki"]

    # Combined command: generate cert AND fetch all files in one SSH session
    combined_gen_command = f"""
export EASYRSA_PKI={easyrsa_pki}

# Generate certificate (ignore if already exists)
{easyrsa_bin} --batch build-client-full {client_name} nopass 2>&1 || true

# Check if certificate was created
if [ -f "{easyrsa_pki}/issued/{client_name}.crt" ]; then
    echo "===CERT_GENERATED_OK==="
    echo '===CA_START==='
    cat {easyrsa_pki}/ca.crt
    echo '===CA_END==='
    echo '===CERT_START==='
    cat {easyrsa_pki}/issued/{client_name}.crt
    echo '===CERT_END==='
    echo '===KEY_START==='
    cat {easyrsa_pki}/private/{client_name}.key
    echo '===KEY_END==='
else
    echo "===CERT_GENERATION_FAILED==="
fi
"""

    for attempt in range(max_retries):
        try:
            logger.info(f"Generating certificate {client_name} (attempt {attempt + 1})")

            success, output = run_ssh_command(server, combined_gen_command, timeout=240)

            if not success:
                logger.warning(f"SSH command failed (attempt {attempt + 1}): {output}")
                if attempt < max_retries - 1:
                    import time
                    time.sleep(15 * (attempt + 1))
                    continue
                return False, None

            # Check if generation was successful
            if "===CERT_GENERATION_FAILED===" in output:
                logger.error(f"Certificate generation failed on server")
                if attempt < max_retries - 1:
                    import time
                    time.sleep(15 * (attempt + 1))
                    continue
                return False, None

            if "===CERT_GENERATED_OK===" not in output:
                logger.error(f"Unexpected output from certificate generation")
                if attempt < max_retries - 1:
                    import time
                    time.sleep(15 * (attempt + 1))
                    continue
                return False, None

            # Parse the certificate files from output
            ovpn_config = parse_cert_output_to_ovpn(server, client_name, output)

            if ovpn_config:
                logger.info(f"Certificate {client_name} generated successfully")
                return True, ovpn_config
            else:
                if attempt < max_retries - 1:
                    import time
                    time.sleep(15 * (attempt + 1))
                    continue
                return False, None

        except Exception as e:
            logger.error(f"Certificate generation error (attempt {attempt + 1}): {e}")
            if attempt < max_retries - 1:
                import time
                time.sleep(15 * (attempt + 1))
                continue

    return False, None


def parse_cert_output_to_ovpn(server: dict, client_name: str, output: str) -> Optional[str]:
    """Parse SSH output containing certificate files and build OVPN config"""
    try:
        # Extract CA cert
        ca_start = output.find("===CA_START===") + len("===CA_START===\n")
        ca_end = output.find("===CA_END===")
        if ca_start < 0 or ca_end < 0:
            logger.error("CA cert markers not found")
            return None
        ca_cert = output[ca_start:ca_end].strip()

        # Extract client cert
        cert_start = output.find("===CERT_START===") + len("===CERT_START===\n")
        cert_end = output.find("===CERT_END===")
        if cert_start < 0 or cert_end < 0:
            logger.error("Client cert markers not found")
            return None
        client_cert = output[cert_start:cert_end].strip()

        # Extract only the certificate part (between BEGIN and END)
        cert_begin = client_cert.find("-----BEGIN CERTIFICATE-----")
        if cert_begin != -1:
            client_cert = client_cert[cert_begin:]

        # Extract client key
        key_start = output.find("===KEY_START===") + len("===KEY_START===\n")
        key_end = output.find("===KEY_END===")
        if key_start < 0 or key_end < 0:
            logger.error("Client key markers not found")
            return None
        client_key = output[key_start:key_end].strip()

        # Validate extracted data
        if not ca_cert or "-----BEGIN CERTIFICATE-----" not in ca_cert:
            logger.error("Invalid CA certificate")
            return None
        if not client_cert or "-----BEGIN CERTIFICATE-----" not in client_cert:
            logger.error("Invalid client certificate")
            return None
        if not client_key or "-----BEGIN" not in client_key:
            logger.error("Invalid client key")
            return None

        # Get server host and ports
        server_host = server.get('server_host', server['host'])
        udp_port = 50080
        tcp_port = 1443

        # Build config
        config = f"""# OpenVPN Client Configuration
# Generated: {datetime.now(timezone.utc).isoformat()}
# Client: {client_name}
# Server: {server['host']}
# Auto fallback: UDP (port {udp_port}) -> TCP (port {tcp_port})

client
dev tun

# Fallback: first try UDP (fast), then TCP (stable for WiFi)
remote {server_host} {udp_port} udp
remote {server_host} {tcp_port} tcp

# Connection settings
remote-random-hostname
resolv-retry infinite
connect-retry 2
connect-retry-max 3
nobind
persist-key
persist-tun
remote-cert-tls server
data-ciphers AES-128-GCM:AES-256-GCM:CHACHA20-POLY1305
cipher AES-128-GCM
verb 3

<ca>
{ca_cert}
</ca>

<cert>
{client_cert}
</cert>

<key>
{client_key}
</key>
"""
        return config

    except Exception as e:
        logger.error(f"Failed to parse certificate output: {e}")
        return None


def revoke_client_certificate(server_id: str, client_name: str) -> bool:
    """Revoke a client certificate"""
    if server_id not in VPN_SERVERS:
        logger.error(f"Unknown server: {server_id}")
        return False

    server = VPN_SERVERS[server_id]

    if not server.get("ssh_password"):
        logger.error(f"No SSH password configured for {server_id}")
        return False

    easyrsa_bin = server["easyrsa_bin"]
    easyrsa_pki = server["easyrsa_pki"]
    keys_path = server["keys_path"]

    # Revoke certificate
    revoke_command = f"""
export EASYRSA_PKI={easyrsa_pki} && \
{easyrsa_bin} --batch revoke {client_name} 2>&1 && \
{easyrsa_bin} gen-crl 2>&1 && \
cp {easyrsa_pki}/crl.pem {keys_path}/crl.pem 2>/dev/null || true
"""

    success, output = run_ssh_command(server, revoke_command)

    if success:
        logger.info(f"Certificate {client_name} revoked successfully")
        return True
    else:
        logger.error(f"Failed to revoke certificate: {output}")
        return False


def check_server_connection(server_id: str) -> Tuple[bool, str]:
    """Check if we can connect to the VPN server"""
    if server_id not in VPN_SERVERS:
        return False, f"Unknown server: {server_id}"

    server = VPN_SERVERS[server_id]

    if not server.get("ssh_password"):
        return False, "No SSH password configured"

    success, output = run_ssh_command(server, "echo 'Connection OK' && hostname")

    if success:
        return True, f"Connected to: {output.strip()}"
    else:
        return False, f"Connection failed: {output}"


# Test function
if __name__ == "__main__":
    import sys

    # Set password from command line for testing
    if len(sys.argv) > 1:
        VPN_SERVERS["KZ-1"]["ssh_password"] = sys.argv[1]

    # Test connection
    success, msg = check_server_connection("KZ-1")
    print(f"Connection test: {success} - {msg}")

    if success:
        # Test certificate generation
        test_client = f"test_client_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        success, config = generate_client_certificate("KZ-1", test_client)

        if success:
            print(f"Certificate generated successfully!")
            print(f"Config length: {len(config)} bytes")
            print("First 500 chars:")
            print(config[:500])
        else:
            print("Certificate generation failed")
