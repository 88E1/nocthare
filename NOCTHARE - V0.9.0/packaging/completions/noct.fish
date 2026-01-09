# Fish completion for noct (Nocthare)
# Install: place in ~/.config/fish/completions/

# Disable file completion by default
complete -c noct -f

# Main options
complete -c noct -s s -l shell -d "Generate shell command"
complete -c noct -s c -l code -d "Generate code"
complete -c noct -s d -l describe -d "Describe command"
complete -c noct -l chat -d "Continue chat session" -x
complete -c noct -l repl -d "Enter BABBLE mode" -x
complete -c noct -l md -d "Enable markdown"
complete -c noct -l no-md -d "Disable markdown"
complete -c noct -l model -d "Specify model" -x -a "ollama/qwen3-coder:30b ollama/llama3.2:latest ollama/mistral:latest"
complete -c noct -l temperature -d "Set temperature" -x -a "0.0 0.5 0.7 1.0 1.5 2.0"
complete -c noct -l top-p -d "Set top-p" -x -a "0.1 0.5 0.9 1.0"
complete -c noct -l functions -d "Enable functions"
complete -c noct -l no-functions -d "Disable functions"
complete -c noct -l cache -d "Enable cache"
complete -c noct -l no-cache -d "Disable cache"
complete -c noct -l visualize -d "Show visualization"
complete -c noct -l create-role -d "Create role" -x
complete -c noct -l show-role -d "Show role" -x
complete -c noct -l list-roles -d "List roles"
complete -c noct -l list-chats -d "List chats"
complete -c noct -l show-chat -d "Show chat" -x
complete -c noct -l install-integration -d "Install shell integration"
complete -c noct -l install-functions -d "Install LLM functions"
complete -c noct -l version -d "Show version"
complete -c noct -l help -d "Show help"
