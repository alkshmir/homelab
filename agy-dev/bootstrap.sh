#!/usr/bin/env bash
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

echo "[agy-dev] Installing base OS packages..."
apt-get update
apt-get install -y --no-install-recommends \
  build-essential \
  ca-certificates \
  curl \
  git \
  jq \
  less \
  libssl-dev \
  locales \
  openssh-client \
  pkg-config \
  procps \
  python3 \
  python3-venv \
  ripgrep \
  tmux \
  unzip \
  vim \
  xz-utils

if apt-cache show gh >/dev/null 2>&1; then
  apt-get install -y --no-install-recommends gh
fi
rm -rf /var/lib/apt/lists/*

if ! locale -a 2>/dev/null | grep -qi '^en_US\.utf8$'; then
  sed -i 's/^# *en_US.UTF-8 UTF-8/en_US.UTF-8 UTF-8/' /etc/locale.gen
  locale-gen en_US.UTF-8
fi

if ! id -u dev >/dev/null 2>&1; then
  groupadd -g 1000 dev || true
  useradd -m -u 1000 -g 1000 -s /bin/bash dev
fi

mkdir -p /home/dev/work /home/dev/.local/bin
if [ ! -f /home/dev/.bashrc ]; then
  cp /etc/skel/.bashrc /home/dev/.bashrc
fi
if [ ! -f /home/dev/.profile ]; then
  cp /etc/skel/.profile /home/dev/.profile
fi

if ! grep -q '# agy-dev path setup' /home/dev/.profile; then
  cat <<'EOF' >> /home/dev/.profile

# agy-dev path setup
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$HOME/.cargo/bin:$PATH"
EOF
fi

if ! grep -q '# agy-dev path setup' /home/dev/.bashrc; then
  cat <<'EOF' >> /home/dev/.bashrc

# agy-dev path setup
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$HOME/.cargo/bin:$PATH"
if command -v mise >/dev/null 2>&1; then
  eval "$(mise activate bash)"
fi
EOF
fi

cat <<'EOF' > /etc/profile.d/agy-dev.sh
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$HOME/.cargo/bin:$PATH"
EOF

install -m 0755 -o 1000 -g 1000 /opt/agy-dev/gh-broker-token /home/dev/.local/bin/gh-broker-token
install -m 0755 -o 1000 -g 1000 /opt/agy-dev/git-credential-gh-broker /home/dev/.local/bin/git-credential-gh-broker
install -m 0755 -o 1000 -g 1000 /opt/agy-dev/gh /home/dev/.local/bin/gh

chown -R 1000:1000 /home/dev/.bashrc /home/dev/.profile /home/dev/work /home/dev/.local
chown 1000:1000 /home/dev

mkdir -p /home/dev/.gemini/antigravity-cli
if [ -s /home/dev/.gemini/antigravity-cli/settings.json ]; then
  jq -s '.[0] * .[1]' /home/dev/.gemini/antigravity-cli/settings.json /opt/agy-dev/settings.json \
    > /home/dev/.gemini/antigravity-cli/settings.json.tmp
  mv /home/dev/.gemini/antigravity-cli/settings.json.tmp /home/dev/.gemini/antigravity-cli/settings.json
else
  cp /opt/agy-dev/settings.json /home/dev/.gemini/antigravity-cli/settings.json
fi
chown 1000:1000 /home/dev/.gemini /home/dev/.gemini/antigravity-cli /home/dev/.gemini/antigravity-cli/settings.json
chmod 0600 /home/dev/.gemini/antigravity-cli/settings.json

runuser -u dev -- git config --global credential.https://github.com.helper /home/dev/.local/bin/git-credential-gh-broker

if ! runuser -u dev -- git config --global user.name >/dev/null 2>&1 || \
   ! runuser -u dev -- git config --global user.email >/dev/null 2>&1; then
  if broker_resp="$(curl -fsS --max-time 5 -X POST http://gh-token-broker.gh-token-broker.svc.cluster.local:8080/token 2>/dev/null)"; then
    bot_name="$(printf '%s' "$broker_resp" | jq -r '.bot_name // empty')"
    bot_email="$(printf '%s' "$broker_resp" | jq -r '.bot_email // empty')"
    if [ -n "$bot_name" ] && [ -n "$bot_email" ]; then
      runuser -u dev -- git config --global user.name "$bot_name"
      runuser -u dev -- git config --global user.email "$bot_email"
    fi
  fi
fi

echo "[agy-dev] Ensuring agy, mise (Go, Python), and rustup/cargo are installed on PVC..."
runuser -u dev -- bash -lc '
  set -euo pipefail
  export HOME=/home/dev
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

  if [ ! -x "$HOME/.local/bin/agy" ]; then
    echo "[agy-dev] Installing Antigravity CLI (agy)..."
    curl -fsSL https://antigravity.google/cli/install.sh | bash
  fi

  if [ ! -x "$HOME/.local/bin/mise" ]; then
    echo "[agy-dev] Installing mise..."
    curl -fsSL https://mise.run | sh
  fi

  if ! "$HOME/.local/bin/mise" which go >/dev/null 2>&1; then
    echo "[agy-dev] Installing Go via mise..."
    "$HOME/.local/bin/mise" use -g go@latest
  fi

  if ! "$HOME/.local/bin/mise" which python >/dev/null 2>&1; then
    echo "[agy-dev] Installing Python via mise..."
    "$HOME/.local/bin/mise" use -g python@latest
  fi

  if [ ! -x "$HOME/.cargo/bin/cargo" ]; then
    echo "[agy-dev] Installing Rust toolchain via rustup..."
    curl --proto "=https" --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path
  fi
'

touch /tmp/agy-dev-ready
echo "[agy-dev] Bootstrap complete. Ready for connections."

if [ -s /home/dev/.gemini/antigravity-cli/antigravity-oauth-token ]; then
  echo "[agy-dev] Found existing OAuth token; starting agy --remote-control in tmux session 'agy'..."
  runuser -u dev -- bash -lc '
    cd /home/dev
    if ! tmux has-session -t agy 2>/dev/null; then
      tmux new-session -d -s agy -c /home/dev "bash -lc \"agy --remote-control; exec bash\""
    fi
  '
else
  echo "[agy-dev] No OAuth token found; skipping agy --remote-control auto-start (complete first-time sign-in)."
fi

exec runuser -u dev -- sleep infinity
