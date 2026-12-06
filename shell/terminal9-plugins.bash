# Terminal9 Bash plugin loader, API version 1.
[[ ${BASH_VERSION-} ]] || return 0

TERMINAL9_PLUGIN_API_VERSION=1
TERMINAL9_LOADED_PLUGINS=()
_terminal9_plugin_dirs=()
_terminal9_plugin_files=()
[[ -n ${TERMINAL9_RESOURCE_ROOT-} ]] &&
    _terminal9_plugin_dirs+=("$TERMINAL9_RESOURCE_ROOT/plugins")
[[ -n ${TERMINAL9_SOURCE_ROOT-} ]] &&
    _terminal9_plugin_dirs+=("$TERMINAL9_SOURCE_ROOT/plugins")
[[ -n ${TERMINAL9_PLUGIN_DIR-} ]] &&
    _terminal9_plugin_dirs+=("$TERMINAL9_PLUGIN_DIR")
_terminal9_plugin_config=${XDG_CONFIG_HOME:-$HOME/.config}/terminal9/plugins
_terminal9_plugin_dirs+=("$_terminal9_plugin_config")
_terminal9_plugin_seen_dirs=()

for _terminal9_plugin_dir in "${_terminal9_plugin_dirs[@]}"; do
    [[ -d $_terminal9_plugin_dir ]] || continue
    _terminal9_plugin_duplicate=0
    for _terminal9_plugin_seen_dir in "${_terminal9_plugin_seen_dirs[@]}"; do
        if [[ $_terminal9_plugin_seen_dir == "$_terminal9_plugin_dir" ]]; then
            _terminal9_plugin_duplicate=1
            break
        fi
    done
    (( _terminal9_plugin_duplicate )) && continue
    _terminal9_plugin_seen_dirs+=("$_terminal9_plugin_dir")
    for _terminal9_plugin_file in "$_terminal9_plugin_dir"/*.bash; do
        [[ -f $_terminal9_plugin_file && -r $_terminal9_plugin_file &&
           ! -L $_terminal9_plugin_file ]] || continue
        _terminal9_plugin_files+=("$_terminal9_plugin_file")
    done
done

# A later directory replaces an earlier plugin with the same filename.
for ((_terminal9_plugin_i = 0;
      _terminal9_plugin_i < ${#_terminal9_plugin_files[@]};
      _terminal9_plugin_i++)); do
    _terminal9_plugin_file=${_terminal9_plugin_files[_terminal9_plugin_i]}
    _terminal9_plugin_name=${_terminal9_plugin_file##*/}
    _terminal9_plugin_overridden=0
    for ((_terminal9_plugin_j = _terminal9_plugin_i + 1;
          _terminal9_plugin_j < ${#_terminal9_plugin_files[@]};
          _terminal9_plugin_j++)); do
        if [[ ${_terminal9_plugin_files[_terminal9_plugin_j]##*/} == "$_terminal9_plugin_name" ]]; then
            _terminal9_plugin_overridden=1
            break
        fi
    done
    (( _terminal9_plugin_overridden )) && continue
    if source "$_terminal9_plugin_file"; then
        TERMINAL9_LOADED_PLUGINS+=("$_terminal9_plugin_file")
    else
        printf 'Terminal9: plugin failed to load: %s\n' \
            "$_terminal9_plugin_file" >&2
    fi
done

unset _terminal9_plugin_dirs _terminal9_plugin_config
unset _terminal9_plugin_seen_dirs _terminal9_plugin_seen_dir
unset _terminal9_plugin_duplicate _terminal9_plugin_dir _terminal9_plugin_file
unset _terminal9_plugin_files _terminal9_plugin_i _terminal9_plugin_j
unset _terminal9_plugin_name _terminal9_plugin_overridden

plugin() {
    local source_file destination_dir destination temporary answer loaded_file loaded loaded_index
    if [[ $# == 2 && $1 == install ]]; then
        source_file=$2
    elif [[ $# == 1 ]]; then
        source_file=$1
    else
        printf 'Usage: plugin <file.bash>\n' >&2
        return 2
    fi
    if [[ $source_file != *.bash || ! -f $source_file ||
          ! -r $source_file || -L $source_file ]]; then
        printf 'Terminal9: expected a readable regular .bash plugin file\n' >&2
        return 2
    fi
    if ! bash -n -- "$source_file"; then
        printf 'Terminal9: plugin has invalid Bash syntax: %s\n' "$source_file" >&2
        return 2
    fi

    destination_dir=${XDG_CONFIG_HOME:-$HOME/.config}/terminal9/plugins
    if [[ -e $destination_dir && ( ! -d $destination_dir || -L $destination_dir ) ]]; then
        printf 'Terminal9: plugin directory is not a regular directory: %s\n' \
            "$destination_dir" >&2
        return 1
    fi
    if [[ ! -d $destination_dir ]]; then
        (umask 077; mkdir -p -- "$destination_dir") || return 1
    fi
    destination=$destination_dir/${source_file##*/}
    if [[ -L $destination || -d $destination ]]; then
        printf 'Terminal9: refusing to replace a symlink or directory: %s\n' \
            "$destination" >&2
        return 1
    fi
    if [[ -e $destination ]] && ! cmp -s -- "$source_file" "$destination"; then
        read -r -p "Replace persistent plugin ${destination##*/}? [y/N] " answer
        case $answer in
            [yY]|[yY][eE][sS]) ;;
            *) printf 'Plugin installation cancelled.\n'; return 1 ;;
        esac
    fi

    temporary=$(mktemp "$destination_dir/.terminal9-plugin.XXXXXX") || return 1
    if ! cp -- "$source_file" "$temporary" || ! chmod 600 -- "$temporary" ||
       ! mv -f -- "$temporary" "$destination"; then
        rm -f -- "$temporary"
        printf 'Terminal9: could not install plugin: %s\n' "$destination" >&2
        return 1
    fi
    loaded=0
    for ((loaded_index = 0;
          loaded_index < ${#TERMINAL9_LOADED_PLUGINS[@]};
          loaded_index++)); do
        loaded_file=${TERMINAL9_LOADED_PLUGINS[loaded_index]}
        if [[ $loaded_file == "$destination" ]]; then
            loaded=1
            break
        fi
        if [[ -f $loaded_file && $loaded_file -ef $source_file ]]; then
            TERMINAL9_LOADED_PLUGINS[loaded_index]=$destination
            loaded=1
            break
        fi
    done
    if (( loaded )); then
        printf 'Installed persistent copy; plugin was already active in this pane: %s\n' \
            "$destination"
        return 0
    fi
    if source "$destination"; then
        loaded=0
        for loaded_file in "${TERMINAL9_LOADED_PLUGINS[@]}"; do
            [[ $loaded_file == "$destination" ]] && loaded=1
        done
        (( loaded )) || TERMINAL9_LOADED_PLUGINS+=("$destination")
        printf 'Installed and loaded plugin: %s\n' "$destination"
    else
        printf 'Plugin was installed but returned an error while loading: %s\n' \
            "$destination" >&2
        return 1
    fi
}

list() {
    local persistent_dir=${XDG_CONFIG_HOME:-$HOME/.config}/terminal9/plugins
    local index=0 file status
    if [[ $# != 1 || $1 != plugins ]]; then
        printf 'Usage: list plugins\n' >&2
        return 2
    fi
    if (( ${#TERMINAL9_LOADED_PLUGINS[@]} == 0 )); then
        printf 'No plugins loaded in this pane.\n'
        return 0
    fi
    printf 'Loaded plugins:\n'
    for file in "${TERMINAL9_LOADED_PLUGINS[@]}"; do
        ((index += 1))
        status='loaded'
        case $file in
            "$persistent_dir/"*)
                if [[ -f $file ]]; then status='persistent'; else status='removed'; fi
                ;;
        esac
        printf '%d. %s [%s]\n' "$index" "$file" "$status"
    done
}

delete() {
    local persistent_dir=${XDG_CONFIG_HOME:-$HOME/.config}/terminal9/plugins
    local -a removable=()
    local file loaded_file is_loaded index=0 selection answer target
    if [[ $# != 1 || $1 != plugins ]]; then
        printf 'Usage: delete plugins\n' >&2
        return 2
    fi
    for file in "$persistent_dir"/*.bash; do
        [[ -f $file && -r $file && ! -L $file ]] || continue
        removable+=("$file")
    done
    if (( ${#removable[@]} == 0 )); then
        printf 'No persistent user plugins found.\n'
        return 0
    fi
    printf 'Persistent plugins:\n'
    for file in "${removable[@]}"; do
        ((index += 1))
        is_loaded=0
        for loaded_file in "${TERMINAL9_LOADED_PLUGINS[@]}"; do
            [[ $loaded_file == "$file" ]] && is_loaded=1
        done
        if (( is_loaded )); then
            printf '%d. %s [loaded]\n' "$index" "${file##*/}"
        else
            printf '%d. %s [not loaded in this pane]\n' "$index" "${file##*/}"
        fi
    done
    read -r -p 'Plugin number to delete (Enter to cancel): ' selection
    [[ -n $selection ]] || return 0
    if [[ ! $selection =~ ^[0-9]+$ ]]; then
        printf 'Invalid plugin number.\n' >&2
        return 2
    fi
    selection=$((10#$selection))
    if (( selection < 1 || selection > ${#removable[@]} )); then
        printf 'Plugin number out of range.\n' >&2
        return 2
    fi
    target=${removable[selection - 1]}
    read -r -p "Permanently delete ${target##*/}? [y/N] " answer
    case $answer in
        [yY]|[yY][eE][sS]) ;;
        *) printf 'Plugin deletion cancelled.\n'; return 1 ;;
    esac
    if rm -- "$target"; then
        printf 'Deleted %s. Its current-shell definitions remain until this pane closes.\n' \
            "${target##*/}"
    else
        printf 'Terminal9: could not delete plugin: %s\n' "$target" >&2
        return 1
    fi
}
