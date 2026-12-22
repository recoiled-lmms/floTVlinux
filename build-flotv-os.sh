#!/usr/bin/env bash
# Build the floTV OS ISO. Run as root in Arch WSL2 from the extracted floTV folder.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
B=/var/tmp/flotv-build; P=$B/profile; A=$P/airootfs; REPO=$B/repo; APP=/usr/local/share/flotv
[[ $EUID == 0 ]] || { echo "Run as root: sudo bash $0"; exit 1; }
[[ -f $SRC/flotv_launcher.py && -f $SRC/assets/flotv-logo.png ]] || { echo "Put this script next to flotv_launcher.py"; exit 1; }

pacman-key --init; pacman-key --populate archlinux
pacman -Syu --noconfirm --needed archlinux-keyring archiso base-devel git sudo python python-pip dconf curl
rm -rf "$B"; mkdir -p "$REPO" "$B/aur"

# AUR packages (and any AUR dependencies) go into a local repository
id flotvbuild &>/dev/null || useradd -m flotvbuild
echo 'flotvbuild ALL=(ALL) NOPASSWD: /usr/bin/pacman' > /etc/sudoers.d/flotvbuild
chown -R flotvbuild "$B/aur" "$REPO"
as() { sudo -u flotvbuild env PKGDEST="$REPO" "$@"; }
aur() {
  local p=$1 dep
  [[ -d $B/aur/$p ]] && return 0
  as git clone --depth 1 "https://aur.archlinux.org/$p.git" "$B/aur/$p"
  [[ -f $B/aur/$p/PKGBUILD ]] || { echo "No AUR package: $p"; exit 1; }
  for dep in $(cd "$B/aur/$p" && as makepkg --printsrcinfo | awk '/^\t(make)?depends(_x86_64)? = /{print $3}'); do
    pacman -T "$dep" >/dev/null && continue
    pacman -Sp "$dep" &>/dev/null || aur "${dep%%[<>=]*}"
  done
  (cd "$B/aur/$p" && as makepkg -s --noconfirm --needed)
  local built; built=$(cd "$B/aur/$p" && as makepkg --packagelist | grep -v -- -debug-)
  pacman -U --noconfirm --needed $built
}
PKGS=(gnome-shell gdm gnome-control-center gnome-console nautilus gnome-software flatpak
  xdg-desktop-portal-gnome xdg-user-dirs xdg-utils gnome-shell-extension-appindicator
  gnome-shell-extension-dash-to-panel networkmanager bluez bluez-utils mpv librsvg python
  python-gobject libayatana-appindicator ttf-dejavu noto-fonts pipewire-pulse pipewire-alsa
  wireplumber mesa vulkan-intel intel-media-driver intel-ucode sof-firmware linux-firmware
  zram-generator iio-sensor-proxy power-profiles-daemon grub efibootmgr os-prober sudo
  google-chrome calamares)
for p in "${PKGS[@]}"; do pacman -Si "$p" &>/dev/null || aur "$p"; done
repo-add "$REPO/flotv.db.tar.gz" "$REPO"/*.pkg.tar.zst

cp -r /usr/share/archiso/configs/releng "$P"
printf '%s\n' "${PKGS[@]}" >> "$P/packages.x86_64"
sort -u -o "$P/packages.x86_64" "$P/packages.x86_64"
printf '\n[flotv]\nSigLevel = Optional TrustAll\nServer = file://%s\n' "$REPO" >> "$P/pacman.conf"
sed -i 's/^iso_name=.*/iso_name="flotv"/' "$P/profiledef.sh"
grep -rl 'archisobasedir=%INSTALL_DIR%' "$P"/{efiboot,syslinux,grub} | xargs sed -i 's/archisobasedir=%INSTALL_DIR%/& copytoram=n/'

# Drop the rescue-disk services (includes SSH and root autologin)
rm -rf "$A/etc/systemd/system" "$A/etc/systemd/network" "$A/etc/systemd/network.conf.d"
mkdir -p "$A"/etc/{systemd/system/{multi-user,bluetooth}.target.wants,sysusers.d,tmpfiles.d,sudoers.d,gdm,xdg/autostart,udev/rules.d,dconf/{profile,db/local.d},flatpak/remotes.d,calamares/modules}
S=$A/etc/systemd/system; U=/usr/lib/systemd/system
ln -s $U/gdm.service "$S/display-manager.service"
ln -s $U/NetworkManager.service "$S/multi-user.target.wants/"
ln -s $U/bluetooth.service "$S/bluetooth.target.wants/"
ln -s $U/bluetooth.service "$S/dbus-org.bluez.service"

# The app, with its own Python environment (same path on host and image)
rm -rf $APP; mkdir -p $APP
cp -r "$SRC"/{flotv,assets,flotv_launcher.py,requirements.txt} $APP/
python -m venv --system-site-packages $APP/.venv
$APP/.venv/bin/pip install -r $APP/requirements.txt
mkdir -p "$A$APP" "$A/usr/local/bin" "$A/usr/share/applications"
cp -a $APP/. "$A$APP/"
printf '#!/bin/sh\nexec %s/.venv/bin/python %s/flotv_launcher.py "$@"\n' $APP $APP > "$A/usr/local/bin/flotv"

desktop() { mkdir -p "$(dirname "$1")"; printf '[Desktop Entry]\nType=Application\nName=%s\nExec=%s\nIcon=%s\nTerminal=false\n' "$2" "$3" "$4" > "$1"; }
ICON=$APP/assets/flotv-logo.png
desktop "$A/etc/xdg/autostart/flotv.desktop" floTV flotv $ICON
# These stop the app writing its own shortcut with the wrong Python
for f in ".local/share/applications/return-to-flotv.desktop" "Desktop/Return to floTV.desktop"; do
  desktop "$A/etc/skel/$f" "Return to floTV" "flotv --return-from-desktop" $ICON
done
desktop "$A/usr/share/applications/install-flotv.desktop" "Install floTV" "sudo -E calamares" drive-harddisk

# Live session: auto-login. The installed system shows the GDM login screen.
echo 'u live 1000 "floTV Live" /home/live /bin/bash' > "$A/etc/sysusers.d/live.conf"
echo 'm live wheel' >> "$A/etc/sysusers.d/live.conf"
printf 'C /home/live - - - - /etc/skel\nZ /home/live - live live\n' > "$A/etc/tmpfiles.d/live.conf"
echo 'live ALL=(ALL) NOPASSWD: ALL' > "$A/etc/sudoers.d/live"
echo '%wheel ALL=(ALL:ALL) ALL' > "$A/etc/sudoers.d/wheel"
printf '[daemon]\nAutomaticLoginEnable=True\nAutomaticLogin=live\n' > "$A/etc/gdm/custom.conf"

printf '[zram0]\nzram-size = ram / 2\n' > "$A/etc/systemd/zram-generator.conf"
echo 'ACTION=="add", KERNEL=="mmcblk[0-9]p1", ATTRS{type}=="SD", RUN+="/usr/bin/systemd-mount --no-block --collect -o nosuid,nodev $devnode /mnt/microsd"' > "$A/etc/udev/rules.d/90-microsd.rules"
curl -fL https://dl.flathub.org/repo/flathub.flatpakrepo -o "$A/etc/flatpak/remotes.d/flathub.flatpakrepo"

# ChromeOS-style GNOME
printf 'user-db:user\nsystem-db:local\n' > "$A/etc/dconf/profile/user"
cat > "$A/etc/dconf/db/local.d/00-flotv" <<'EOF'
[org/gnome/shell]
enabled-extensions=['dash-to-panel@jderose9.github.com', 'appindicatorsupport@rgcjonas.gmail.com']
favorite-apps=['google-chrome.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Software.desktop', 'org.gnome.Settings.desktop', 'return-to-flotv.desktop', 'install-flotv.desktop']
welcome-dialog-last-shown-version='999'

[org/gnome/desktop/session]
idle-delay=uint32 0

[org/gnome/settings-daemon/plugins/power]
sleep-inactive-ac-type='nothing'

[org/gnome/settings-daemon/plugins/media-keys]
custom-keybindings=['/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/home/']

[org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/home]
name='floTV Home'
command='flotv --home'
binding='<Super>Home'
EOF
dconf compile "$A/etc/dconf/db/local" "$A/etc/dconf/db/local.d"

# Calamares installer
C=$A/etc/calamares; M=$C/modules
cat > $C/settings.conf <<'EOF'
modules-search: [ local ]
sequence:
  - show: [ welcome, locale, keyboard, partition, users, summary ]
  - exec: [ partition, mount, unpackfs, machineid, fstab, locale, keyboard, localecfg, users, networkcfg, hwclock, shellprocess, grubcfg, bootloader, umount ]
  - show: [ finished ]
branding: default
prompt-install: true
EOF
cat > $M/unpackfs.conf <<'EOF'
unpack:
  - source: /run/archiso/bootmnt/arch/x86_64/airootfs.sfs
    sourcefs: squashfs
    destination: ""
EOF
cat > $M/users.conf <<'EOF'
defaultGroups: [ wheel, video, input, network ]
sudoersGroup: wheel
setRootPassword: false
doAutologin: false
user:
  shell: /bin/bash
EOF
printf 'efiSystemPartition: "/boot/efi"\nuserSwapChoices: [ none ]\ninitialSwapChoice: none\n' > $M/partition.conf
cat > $M/bootloader.conf <<'EOF'
efiBootLoader: "grub"
grubInstall: "grub-install"
grubMkconfig: "grub-mkconfig"
grubCfg: "/boot/grub/grub.cfg"
grubProbe: "grub-probe"
efiBootMgr: "efibootmgr"
installEFIFallback: true
EOF
printf 'dontChroot: false\ntimeout: 900\nscript:\n  - "/usr/local/bin/flotv-postinstall"\n' > $M/shellprocess.conf
cat > "$A/usr/local/bin/flotv-postinstall" <<'EOF'
#!/bin/bash
set -e
rm -f /etc/sysusers.d/live.conf /etc/tmpfiles.d/live.conf /etc/sudoers.d/live
rm -f /usr/share/applications/install-flotv.desktop /etc/mkinitcpio.conf.d/archiso.conf
rm -f /etc/systemd/journald.conf.d/volatile-storage.conf /etc/systemd/logind.conf.d/do-not-suspend.conf
printf '[daemon]\n' > /etc/gdm/custom.conf
passwd -l root
cp /usr/lib/modules/*/vmlinuz /boot/vmlinuz-linux
cat > /etc/mkinitcpio.d/linux.preset <<'P'
ALL_kver="/boot/vmlinuz-linux"
PRESETS=('default')
default_image="/boot/initramfs-linux.img"
P
mkinitcpio -P
pacman-key --init
pacman-key --populate archlinux
echo 'Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch' > /etc/pacman.d/mirrorlist
EOF

# mkarchiso ignores file modes, so set them here
cat >> "$P/profiledef.sh" <<'EOF'
file_permissions+=(
  ["/usr/local/bin/flotv"]="0:0:755"
  ["/usr/local/bin/flotv-postinstall"]="0:0:755"
  ["/etc/sudoers.d/live"]="0:0:440"
  ["/etc/sudoers.d/wheel"]="0:0:440"
  ["/etc/skel/Desktop/Return to floTV.desktop"]="0:0:755"
)
EOF
mkarchiso -v -w "$B/work" -o "$B/out" "$P"
cp "$B"/out/*.iso "$SRC/"
rm /etc/sudoers.d/flotvbuild
echo "Done. ISO copied to $SRC"
