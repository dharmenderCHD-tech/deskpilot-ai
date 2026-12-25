RUNBOOKS = [
    {
        "id": "RB-VPN-001",
        "title": "VPN connection fails: certificate and local network checks",
        "category": "VPN",
        "keywords": ["vpn", "certificate", "split tunnel", "connection", "timeout", "no route"],
        "body": (
            "Confirm the VPN client is fully updated and that the device has an active local internet connection. "
            "Verify the certificate is present and not expired. Do not disable certificate validation. "
            "If several users in the same location report the same VPN failure, treat it as a possible widespread outage "
            "and check the service status before changing local configuration."
        ),
    },
    {
        "id": "RB-VPN-002",
        "title": "VPN works from another network but fails on office Wi-Fi",
        "category": "VPN",
        "keywords": ["vpn", "office", "wifi", "hotspot", "dns", "network"],
        "body": (
            "Ask whether the VPN succeeds through a known working network such as a personal hotspot. "
            "If it succeeds elsewhere and fails only on the office or managed Wi-Fi, collect the DNS result and "
            "route to the network team. Do not bypass network policy or use a public VPN."
        ),
    },
    {
        "id": "RB-EMAIL-001",
        "title": "Email cannot send or receive",
        "category": "Email",
        "keywords": ["email", "mail", "outlook", "send", "receive", "sync"],
        "body": (
            "Check service status, account reachability, mailbox storage, and network connectivity. "
            "For a client-only issue, restart Outlook and verify the account's password prompt. "
            "Escalate repeated service-wide mail failures to the messaging team."
        ),
    },
    {
        "id": "RB-ACCOUNT-001",
        "title": "Account lockout troubleshooting",
        "category": "Account",
        "keywords": ["locked", "lockout", "password", "account", "signin", "login"],
        "body": (
            "Confirm the exact username and whether other services also reject the account. "
            "Use the identity team's approved reset and unlock process. Verify the user before revealing account details."
        ),
    },
    {
        "id": "RB-UBUNTU-001",
        "title": "Ubuntu VPN and network troubleshooting",
        "category": "VPN",
        "keywords": ["ubuntu", "linux", "vpn", "dns", "network", "certificate", "error"],
        "body": (
            "For Ubuntu VPN failures, verify the VPN client package, system DNS settings, time synchronization, "
            "and the active certificate. Collect the exact client error code and confirm whether the issue occurs "
            "on another network before escalation."
        ),
    },
    {
        "id": "RB-THUNDERBIRD-001",
        "title": "Thunderbird email setup and authentication",
        "category": "Email",
        "keywords": ["thunderbird", "email", "smtp", "imap", "authentication", "mail"],
        "body": (
            "Verify the organization-approved incoming IMAP and outgoing SMTP hostnames, ports, encryption modes, "
            "and account authentication type. Confirm mailbox storage and network reachability. Do not disable "
            "certificate validation or share account passwords."
        ),
    },
    {
        "id": "RB-SOFTWARE-001",
        "title": "Software access request approval policy",
        "category": "Software",
        "keywords": ["software", "application", "access", "approval", "license", "jira", "authorization"],
        "body": (
            "Software access requires documented manager approval and a valid business justification. "
            "Identify the exact application and role requested. The service desk may prepare the request but "
            "must not grant access or create an account automatically."
        ),
    },
]
