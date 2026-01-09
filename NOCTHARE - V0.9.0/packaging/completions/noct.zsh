#compdef noct

# Zsh completion for noct (Nocthare)
# Install: place in $fpath or source directly

_noct() {
    local -a opts
    opts=(
        '-s[Generate shell command]::'
        '--shell[Generate shell command]::'
        '-c[Generate code]::'
        '--code[Generate code]::'
        '-d[Describe command]::'
        '--describe[Describe command]::'
        '--chat[Continue chat session]:session name:_noct_chats'
        '--repl[Enter BABBLE mode]:session name:'
        '--md[Enable markdown]'
        '--no-md[Disable markdown]'
        '--model[Specify model]:model name:_noct_models'
        '--temperature[Set temperature]:temperature:(0.0 0.5 0.7 1.0 1.5 2.0)'
        '--top-p[Set top-p]:top-p:(0.1 0.5 0.9 1.0)'
        '--functions[Enable functions]'
        '--no-functions[Disable functions]'
        '--cache[Enable cache]'
        '--no-cache[Disable cache]'
        '--visualize[Show visualization]'
        '--create-role[Create role]:role name:'
        '--show-role[Show role]:role name:_noct_roles'
        '--list-roles[List roles]'
        '--list-chats[List chats]'
        '--show-chat[Show chat]:chat name:_noct_chats'
        '--version[Show version]'
        '--help[Show help]'
    )

    _arguments -s $opts '*:prompt:'
}

_noct_models() {
    local -a models
    models=(
        'ollama/qwen3-coder:30b:Qwen3 Coder 30B (local)'
        'ollama/llama3.2:latest:Llama 3.2 (local)'
        'ollama/mistral:latest:Mistral (local)'
        'ollama/codellama:latest:Code Llama (local)'
    )
    _describe 'model' models
}

_noct_chats() {
    local -a chats
    if (( $+commands[noct] )); then
        chats=(${(f)"$(noct --list-chats 2>/dev/null | grep -oP '^\S+')"})
        _describe 'chat session' chats
    fi
}

_noct_roles() {
    local -a roles
    roles=(
        'shell:Shell command generator'
        'code:Code generator'
        'default:Default assistant'
        'describe_shell:Shell command explainer'
    )
    if (( $+commands[noct] )); then
        roles+=(${(f)"$(noct --list-roles 2>/dev/null | grep -oP '^\S+')"})
    fi
    _describe 'role' roles
}

_noct "$@"
