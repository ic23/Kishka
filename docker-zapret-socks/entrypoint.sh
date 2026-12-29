#!/usr/bin/env bash
set -euo pipefail

ZAPRET_DIR="/opt/zapret"
STATE_DIR="$ZAPRET_DIR/.state"
CONF_FILE="$ZAPRET_DIR/conf.env"
FLOWSEAL_REPO="https://github.com/Flowseal/zapret-discord-youtube"

STRATEGY="${ZAPRET_STRATEGY:-general (ALT11).nfqws2}"
STRATEGY_REF="${ZAPRET_STRATEGY_REF:-main}"
ZAPRET2_VERSION="${ZAPRET2_VERSION:-v1.0.8}"
UPDATE_INTERVAL="${ZAPRET_UPDATE_INTERVAL:-21600}"

SOCKS_PID=""
ZAPRET_PID=""
STOPPING=0

mkdir -p "$STATE_DIR"

log() { echo "[entrypoint] $(date '+%H:%M:%S') $*"; }

write_conf() {
    cat > "$CONF_FILE" <<EOF
strategy="$STRATEGY"
interface=any
gamefiltertcp=false
gamefilterudp=false
firewall_backend=nftables
EOF
}

stop_zapret() {
    "$ZAPRET_DIR/service.sh" kill >/dev/null 2>&1 || true
    if [ -n "$ZAPRET_PID" ]; then
        kill "$ZAPRET_PID" 2>/dev/null || true
        for _ in 1 2 3 4 5 6 7 8 9 10; do
            kill -0 "$ZAPRET_PID" 2>/dev/null || break
            sleep 0.2
        done
        kill -9 "$ZAPRET_PID" 2>/dev/null || true
        wait "$ZAPRET_PID" 2>/dev/null || true
        ZAPRET_PID=""
    fi
}

start_zapret() {
    write_conf
    log "starting zapret: strategy=$STRATEGY"
    "$ZAPRET_DIR/service.sh" run --config "$CONF_FILE" &
    ZAPRET_PID=$!
    sleep 1
    if ! kill -0 "$ZAPRET_PID" 2>/dev/null; then
        log "ERROR: zapret exited right after start"
        wait "$ZAPRET_PID" 2>/dev/null || true
        ZAPRET_PID=""
        return 1
    fi
}

# Flowseal stores the active IP list in .service/ipset-service.txt, while
# lists/ipset-all.txt in git is a disabled placeholder (203.0.113.113/32).
# Copy the real list into lists/ipset-all.txt for the --ipset=... profiles.
# Returns 0 = unchanged, 2 = list updated, 1 = source missing/empty
sync_ipset_list() {
    local src="$ZAPRET_DIR/zapret-latest/.service/ipset-service.txt"
    local dst="$ZAPRET_DIR/zapret-latest/lists/ipset-all.txt"
    local lines
    if [ ! -s "$src" ]; then
        log "ipset source not found: $src (keeping current lists/ipset-all.txt)"
        return 1
    fi
    lines=$(wc -l < "$src" | tr -d ' ')
    if [ "$lines" -lt 100 ]; then
        log "ipset source looks empty/placeholder ($lines lines), keeping current list"
        return 1
    fi
    if [ -f "$dst" ] && cmp -s "$src" "$dst"; then
        return 0
    fi
    mkdir -p "$(dirname "$dst")"
    cp "$src" "$dst.tmp" && mv "$dst.tmp" "$dst"
    log "ipset-all.txt updated from Flowseal .service/ipset-service.txt ($lines lines)"
    return 2
}

# Returns: 0 = already fresh, 2 = updated, 1 = check/update failed (old strategies kept)
update_strategies() {
    local remote_sha saved_sha backup_dir
    if ! command -v git >/dev/null 2>&1; then
        log "git not found, skipping strategy update"
        return 1
    fi
    remote_sha=$(git ls-remote "$FLOWSEAL_REPO" "refs/heads/$STRATEGY_REF" 2>/dev/null | awk '{print $1}' | head -n1 || true)
    if [ -z "$remote_sha" ]; then
        log "cannot check Flowseal $STRATEGY_REF (no network/GitHub?), keeping current strategies"
        return 1
    fi
    saved_sha=""
    if [ -f "$STATE_DIR/flowseal.sha" ]; then
        saved_sha=$(cat "$STATE_DIR/flowseal.sha" 2>/dev/null || true)
    fi
    if [ "$remote_sha" = "$saved_sha" ]; then
        return 0
    fi

    log "updating strategies: Flowseal $STRATEGY_REF @ ${remote_sha:0:12} (zapret2 $ZAPRET2_VERSION)"
    stop_zapret

    backup_dir="$STATE_DIR/backup"
    rm -rf "$backup_dir"
    mkdir -p "$backup_dir"
    if [ -d "$ZAPRET_DIR/zapret-latest" ]; then
        cp -a "$ZAPRET_DIR/zapret-latest" "$backup_dir/zapret-latest"
    fi
    if [ -d "$ZAPRET_DIR/generated-strategies" ]; then
        cp -a "$ZAPRET_DIR/generated-strategies" "$backup_dir/generated-strategies"
    fi

    if ( cd "$ZAPRET_DIR" \
        && ./service.sh download-deps -z2 "$ZAPRET2_VERSION" -s "$STRATEGY_REF" \
        && python3 convert_zapret1_to_zapret2.py --all --force --no-validate \
            --input-dir zapret-latest \
            --output-dir generated-strategies \
            --runtime-dir zapret-latest \
            --nfqws2 zapret2-latest/nfqws2 \
            --lua-dir zapret2-latest/lua \
        && ls generated-strategies/*.nfqws2 >/dev/null ) >> "$STATE_DIR/update.log" 2>&1; then
        sync_ipset_list || true
        echo "$remote_sha" > "$STATE_DIR/flowseal.sha"
        rm -rf "$backup_dir"
        log "strategies updated successfully"
        return 2
    fi

    log "strategy update failed, restoring previous strategies (log: $STATE_DIR/update.log)"
    if [ -d "$backup_dir/zapret-latest" ]; then
        rm -rf "$ZAPRET_DIR/zapret-latest"
        cp -a "$backup_dir/zapret-latest" "$ZAPRET_DIR/zapret-latest"
    fi
    if [ -d "$backup_dir/generated-strategies" ]; then
        rm -rf "$ZAPRET_DIR/generated-strategies"
        cp -a "$backup_dir/generated-strategies" "$ZAPRET_DIR/generated-strategies"
    fi
    rm -rf "$backup_dir"
    return 1
}

cleanup() {
    STOPPING=1
    stop_zapret
    if [ -n "$SOCKS_PID" ]; then
        kill "$SOCKS_PID" 2>/dev/null || true
        wait "$SOCKS_PID" 2>/dev/null || true
        SOCKS_PID=""
    fi
}
trap 'cleanup; exit 0' SIGTERM SIGINT

cd "$ZAPRET_DIR"
log "strategy: $STRATEGY | ref: $STRATEGY_REF | update interval: ${UPDATE_INTERVAL}s | zapret2: $ZAPRET2_VERSION"

write_conf
python3 /usr/local/bin/socks5.py &
SOCKS_PID=$!
sleep 0.3
if ! kill -0 "$SOCKS_PID" 2>/dev/null; then
    log "ERROR: socks5.py exited immediately"
    exit 1
fi

last_check=$(date +%s)
if [ "$UPDATE_INTERVAL" -gt 0 ]; then
    set +e
    update_strategies
    rc=$?
    set -e
    log "startup strategy update result: $rc (0=fresh, 2=updated, 1=skipped/error)"
fi
sync_ipset_list || true

start_zapret || true

while [ "$STOPPING" -eq 0 ]; do
    sleep 1 &
    wait $! 2>/dev/null || true
    if [ "$STOPPING" -ne 0 ]; then
        break
    fi

    if [ -z "$ZAPRET_PID" ] || ! kill -0 "$ZAPRET_PID" 2>/dev/null; then
        log "zapret is not running, restarting in 5s..."
        sleep 5 &
        wait $! 2>/dev/null || true
        if [ "$STOPPING" -ne 0 ]; then
            break
        fi
        start_zapret || true
        continue
    fi

    if [ "$UPDATE_INTERVAL" -gt 0 ]; then
        now=$(date +%s)
        if [ $((now - last_check)) -ge "$UPDATE_INTERVAL" ]; then
            last_check=$now
            set +e
            update_strategies
            rc=$?
            set -e
            log "periodic strategy update result: $rc"
            if [ -z "$ZAPRET_PID" ] || ! kill -0 "$ZAPRET_PID" 2>/dev/null; then
                start_zapret || true
            fi
        fi
    fi
done
