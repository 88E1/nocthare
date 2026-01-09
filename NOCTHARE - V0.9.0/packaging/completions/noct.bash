# Bash completion for noct (Nocthare)
# Install: source this file or add to ~/.bash_completion.d/

_noct_completions() {
    local cur prev opts
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    # Main options
    opts="--shell --code --describe --chat --repl --md --no-md --model \
          --temperature --top-p --functions --no-functions --cache --no-cache \
          --visualize --create-role --show-role --list-roles --list-chats \
          --show-chat --install-integration --install-functions --version --help"

    # Handle specific option arguments
    case "${prev}" in
        --model)
            # Suggest common local models
            local models="ollama/qwen3-coder:30b ollama/llama3.2:latest ollama/mistral:latest"
            COMPREPLY=( $(compgen -W "${models}" -- ${cur}) )
            return 0
            ;;
        --temperature)
            COMPREPLY=( $(compgen -W "0.0 0.5 0.7 1.0 1.5 2.0" -- ${cur}) )
            return 0
            ;;
        --top-p)
            COMPREPLY=( $(compgen -W "0.1 0.5 0.9 1.0" -- ${cur}) )
            return 0
            ;;
        --chat|--repl|--show-chat)
            # Try to list existing chats
            if command -v noct &> /dev/null; then
                local chats=$(noct --list-chats 2>/dev/null | grep -oP '^\S+')
                COMPREPLY=( $(compgen -W "${chats}" -- ${cur}) )
            fi
            return 0
            ;;
        --show-role)
            # Try to list existing roles
            if command -v noct &> /dev/null; then
                local roles=$(noct --list-roles 2>/dev/null | grep -oP '^\S+')
                COMPREPLY=( $(compgen -W "${roles}" -- ${cur}) )
            fi
            return 0
            ;;
    esac

    # Complete options
    if [[ ${cur} == -* ]]; then
        COMPREPLY=( $(compgen -W "${opts}" -- ${cur}) )
        return 0
    fi
}

complete -F _noct_completions noct
