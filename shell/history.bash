# Loaded only by Terminal9's interactive Bash rc. Nothing privileged opens a
# pathname supplied by the shell, reads a user's history, or runs Terminal9.
_terminal9_history_key() {
    local helper=/usr/libexec/terminal9-network/history-helper token=$1
    # Drop any cached sudo timestamp. Then probe for true NOPASSWD behavior.
    /usr/bin/sudo -K >/dev/null 2>&1 || true
    if /usr/bin/sudo -kn -- "$helper" </dev/null >/dev/null 2>&1; then
        printf '%s\n' 'Terminal9: sudo does not require authentication here; history stays locked.' >&2
        return 1
    fi
    (
        # Let the tty interrupt sudo on Esc, without reading the password ourselves.
        local tty_mode
        tty_mode=$(/usr/bin/stty -g </dev/tty) || exit 1
        trap '/usr/bin/stty "$tty_mode" </dev/tty' EXIT
        trap 'exit 1' INT TERM HUP
        /usr/bin/stty isig intr '^[' </dev/tty || exit 1
        printf '%s\n' "$token" | /usr/bin/sudo -k -p 'Unlock Terminal9 history (press Esc to cancel; sudo password for %p): ' -- "$helper"
    )
}

_terminal9_history_sync() {
    [[ ${_terminal9_history_in-} && -o history ]] || return 0
    local last cmd ack event_number
    # The history number and entry come from Bash, after HISTIGNORE/HISTCONTROL.
    # A sentinel preserves trailing newlines through command substitution.
    last=$(HISTTIMEFORMAT= builtin history 1; printf .)
    last=${last%$'\n.'}
    [[ $last != "$_terminal9_history_last" ]] || return 0
    _terminal9_history_last=$last
    [[ $last =~ ^[[:blank:]]*[0-9]+[\*\ ][[:blank:]](.*)$ ]] || return 0
    cmd=${BASH_REMATCH[1]}
    [[ $cmd ]] || return 0
    if ! printf '%s\0' "$cmd" >&"$_terminal9_history_in" ||
       ! IFS= read -r -d '' -u "$_terminal9_history_out" ack; then
        printf '%s\n' 'Terminal9: history saving stopped; this shell will not write plaintext.' >&2
        unset _terminal9_history_in
        unset TERMINAL9_HISTORY_SESSION_ACTIVE
    elif [[ $ack == S ]] &&
         [[ $last =~ ^[[:blank:]]*([0-9]+)[\*\ ][[:blank:]] ]]; then
        event_number=${BASH_REMATCH[1]}
        history -d "$event_number"
        _terminal9_history_last=$(HISTTIMEFORMAT= builtin history 1; printf .)
        _terminal9_history_last=${_terminal9_history_last%$'\n.'}
    fi
    return 0
}

_terminal9_history_load() {
    local legacy=$1 entry last history_size history_count=0 target
    local had_histcontrol=${HISTCONTROL+x} old_histcontrol=${HISTCONTROL-}
    local had_histignore=${HISTIGNORE+x} old_histignore=${HISTIGNORE-}
    shift
    history_size=${HISTSIZE:-500}
    HISTSIZE=-1 HISTCONTROL= HISTIGNORE=
    builtin history -c
    if [[ -f $legacy && -r $legacy && ! -L $legacy && -O $legacy ]]; then
        local legacy_stat legacy_links legacy_size
        legacy_stat=$(/usr/bin/stat -c '%h %s' -- "$legacy" 2>/dev/null)
        read -r legacy_links legacy_size <<< "$legacy_stat"
        if [[ $legacy_links == 1 && $legacy_size =~ ^[0-9]+$ ]] &&
           ((legacy_size <= 16777216)); then
            builtin history -r "$legacy"
        fi
    fi
    for entry in "$@"; do
        [[ $entry ]] && builtin history -s -- "$entry"
    done
    last=$(HISTTIMEFORMAT= builtin history 1; printf .)
    last=${last%$'\n.'}
    if [[ $last =~ ^[[:blank:]]*([0-9]+)[*[:blank:]]+[[:blank:]] ]]; then
        history_count=${BASH_REMATCH[1]}
    fi
    target=$((history_count + 10000))
    if [[ $history_size =~ ^[0-9]+$ ]] && ((history_size < target)); then
        history_size=$target
    fi
    HISTSIZE=$history_size
    if [[ $had_histcontrol ]]; then HISTCONTROL=$old_histcontrol; else unset HISTCONTROL; fi
    if [[ $had_histignore ]]; then HISTIGNORE=$old_histignore; else unset HISTIGNORE; fi
}

_terminal9_history_open() {
    local legacy=$1 entry
    [[ -x ${TERMINAL9_HISTORY_BIN-} && -t 0 ]] || return 0
    printf '%s\n' 'Terminal9: authenticate to recall and save history. Press Esc at the password prompt for a memory-only session.' >&2
    coproc T9_VAULT { exec "$TERMINAL9_HISTORY_BIN" --history-session; }
    _terminal9_history_out=${T9_VAULT[0]} _terminal9_history_in=${T9_VAULT[1]}
    # Run sudo in the foreground so it can authenticate on the controlling TTY.
    local token
    if ! IFS= read -ru "$_terminal9_history_out" token || ! _terminal9_history_key "$token" ||
       ! printf '!' >&"$_terminal9_history_in"; then
        unset token
        exec {_terminal9_history_in}>&- {_terminal9_history_out}<&-
        unset _terminal9_history_in _terminal9_history_out
        _terminal9_history_load "$legacy"
        printf '%s\n' 'Terminal9: memory-only session; legacy history is RAM-only if available, encrypted history remains locked, and new commands will not be saved.' >&2
        return 0
    fi
    unset token
    local -a saved=()
    while IFS= read -r -d '' -u "$_terminal9_history_out" entry; do
        if [[ $entry ]]; then saved+=("$entry"); continue; fi
        _terminal9_history_load "$legacy" "${saved[@]}"
        _terminal9_history_last=$(HISTTIMEFORMAT= builtin history 1; printf .)
        _terminal9_history_last=${_terminal9_history_last%$'\n.'}
        PROMPT_COMMAND+=('_terminal9_history_sync')
        export TERMINAL9_HISTORY_SESSION_ACTIVE=1
        return 0
    done
    exec {_terminal9_history_out}<&- {_terminal9_history_in}>&-
    unset _terminal9_history_in _terminal9_history_out
    return 0
}
