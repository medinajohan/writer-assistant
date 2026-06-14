# Bash tab-completion for the `wa` (writer-assistant) command.
#
# Load it by adding this line to your ~/.bashrc (use this file's absolute path,
# e.g. from the repo root: echo "source $(pwd)/completions/wa.bash" >> ~/.bashrc):
#     source /path/to/writer-assistant/completions/wa.bash
#
# It completes:
#   * subcommands            wa <TAB>          -> doctor import edit ...
#   * session names          wa edit ka<TAB>   -> karakali
#   * file paths             wa import <TAB>   -> *.docx, dirs, ...
#
# Session names are fetched live from `wa __complete sessions`, so they always
# reflect the current .wa/ workspace.

_wa_complete() {
    local cur prev cword
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"
    cword="${COMP_CWORD}"

    # First word after `wa`: complete subcommands.
    if [[ "${cword}" -eq 1 ]]; then
        COMPREPLY=( $(compgen -W "$(wa __complete commands 2>/dev/null)" -- "${cur}") )
        return 0
    fi

    local subcmd="${COMP_WORDS[1]}"

    # Flags: when the user is typing an option, offer the ones for this subcommand.
    if [[ "${cur}" == -* ]]; then
        case "${subcmd}" in
            import)  COMPREPLY=( $(compgen -W "--name --from" -- "${cur}") ) ;;
            export)  COMPREPLY=( $(compgen -W "--to -o --output --reference-doc --no-reference" -- "${cur}") ) ;;
            convert) COMPREPLY=( $(compgen -W "--from --to --reference-doc" -- "${cur}") ) ;;
            config)  COMPREPLY=( $(compgen -W "--local --list --unset" -- "${cur}") ) ;;
            list)    COMPREPLY=( $(compgen -W "--archived" -- "${cur}") ) ;;
        esac
        return 0
    fi

    # The value right after --reference-doc / -o is a file path.
    case "${prev}" in
        --reference-doc|-o|--output) COMPREPLY=( $(compgen -f -- "${cur}") ); return 0 ;;
    esac

    case "${subcmd}" in
        edit|export|status|work|apply|archive)
            # First positional after the subcommand is an active session name.
            if [[ "${cword}" -eq 2 ]]; then
                COMPREPLY=( $(compgen -W "$(wa __complete sessions 2>/dev/null)" -- "${cur}") )
            fi
            ;;
        restore|delete)
            # these take an ARCHIVED session name.
            if [[ "${cword}" -eq 2 ]]; then
                COMPREPLY=( $(compgen -W "$(wa __complete archived 2>/dev/null)" -- "${cur}") )
            fi
            ;;
        import|convert)
            # These take file paths.
            COMPREPLY=( $(compgen -f -- "${cur}") )
            ;;
        config)
            # First positional is a config key; if the key is workspace.mode,
            # offer its allowed values as the second positional.
            if [[ "${cword}" -eq 2 ]]; then
                COMPREPLY=( $(compgen -W "$(wa __complete config-keys 2>/dev/null)" -- "${cur}") )
            elif [[ "${cword}" -eq 3 && "${COMP_WORDS[2]}" == "workspace.mode" ]]; then
                COMPREPLY=( $(compgen -W "in-project global" -- "${cur}") )
            fi
            ;;
    esac
    return 0
}

complete -F _wa_complete wa
