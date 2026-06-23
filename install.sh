#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

# ==========================================
# STATIC LAB VARIABLES
# ==========================================
DOMAIN="pyle.lan"
SUDO_GID="474200512"
# ==========================================

echo "==============================================="
echo " Samba4 AD Domain Join & Configurator"
echo "==============================================="

# 1. Verify Root Privileges
if [ "$EUID" -ne 0 ]; then
  echo "❌ Error: This script must be run as root. Please use sudo."
  exit 1
fi

# 2. Gather Dynamic Inputs
read -p "Enter the IP address of your Samba DC: " DC_IP
read -p "Enter your Domain Admin username [Administrator]: " ADMIN_USER
ADMIN_USER=${ADMIN_USER:-Administrator}

# 3. Configure DNS via Netplan
echo "==> Configuring DNS override..."
# Dynamically find the primary network interface
INTERFACE=$(ip route | grep default | sed -e "s/^.*dev.//" -e "s/.proto.*//")

# Create a drop-in netplan override that ignores DHCP DNS and uses the DC
cat <<EOF > /etc/netplan/99-ad-dns.yaml
network:
  version: 2
  ethernets:
    $INTERFACE:
      dhcp4-overrides:
        use-dns: false
      nameservers:
        addresses: [$DC_IP]
        search: [$DOMAIN]
EOF

netplan apply
echo "✅ Netplan updated for interface $INTERFACE to use DNS: $DC_IP"

# 4. Install Required Packages
echo "==> Installing required packages (this may take a moment)..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq realmd sssd sssd-tools libnss-sss libpam-sss adcli samba-common-bin packagekit
echo "✅ Packages installed."

# 5. Discover and Join Domain
echo "==> Discovering domain $DOMAIN..."
realm discover $DOMAIN

echo "==> Joining domain $DOMAIN..."
echo "⚠️  You will now be prompted for the password for $ADMIN_USER@$DOMAIN"
realm join -U $ADMIN_USER $DOMAIN
echo "✅ Successfully joined the domain."

# 6. Configure Home Directories
echo "==> Enabling automatic home directory creation..."
pam-auth-update --enable mkhomedir
echo "✅ Home directories configured."

# 7. Configure Sudo Rights (The GID Bypass)
echo "==> Configuring sudo privileges for Domain Admins..."
# Remove any existing conflicting file to prevent sudo syntax errors
rm -f /etc/sudoers.d/domain_admins

# Inject the exact numeric GID
cat <<EOF > /etc/sudoers.d/domain_admins
%#$SUDO_GID ALL=(ALL:ALL) ALL
EOF

chmod 0440 /etc/sudoers.d/domain_admins
echo "✅ Sudoers configured with GID $SUDO_GID."

# 8. Restart and Clear Caches
echo "==> Restarting services and clearing SSSD cache..."
sss_cache -E
systemctl restart sssd
systemctl restart ssh
echo "✅ Services restarted."

echo "==============================================="
echo " 🎉 SUCCESS! The machine is now domain joined. "
echo "==============================================="
echo "You can now log in via SSH using: ssh username@$DOMAIN@<machine-ip>"
echo "Or use 'su - username@$DOMAIN' to test it locally."
