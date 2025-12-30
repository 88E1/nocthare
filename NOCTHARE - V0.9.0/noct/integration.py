bash_integration = """
# Nocthare integration BASH v0.2
_noct_bash() {
if [[ -n "$READLINE_LINE" ]]; then
    READLINE_LINE=$(noct --shell <<< "$READLINE_LINE" --no-interaction)
    READLINE_POINT=${#READLINE_LINE}
fi
}
bind -x '"\\C-l": _noct_bash'
# Nocthare integration BASH v0.2
"""

zsh_integration = """
# Nocthare integration ZSH v0.2
_noct_zsh() {
if [[ -n "$BUFFER" ]]; then
    _noct_prev_cmd=$BUFFER
    BUFFER+="⌛"
    zle -I && zle redisplay
    BUFFER=$(noct --shell <<< "$_noct_prev_cmd" --no-interaction)
    zle end-of-line
fi
}
zle -N _noct_zsh
bindkey ^l _noct_zsh
# Nocthare integration ZSH v0.2
"""
