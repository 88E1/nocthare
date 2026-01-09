Name:           nocthare
Version:        0.9.0
Release:        1%{?dist}
Summary:        AI-powered shell assistant with security-first design

License:        MIT
URL:            https://github.com/nocthare/nocthare
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  python3-pip
BuildRequires:  python3-setuptools

Requires:       python3 >= 3.11
Requires:       python3-typer
Requires:       python3-rich

Recommends:     ollama
Recommends:     bubblewrap
Suggests:       firejail
Suggests:       docker

%description
Nocthare is an intelligent shell assistant that bridges natural language
and system commands. Features include:

* Plan→Preview→Apply workflow for safe command execution
* Local-first LLM support (Ollama by default)
* Comprehensive security controls and sandboxing
* Audit logging with automatic redaction
* Checkpoint/rollback support

Nocthare is designed for developers and system administrators who need
AI assistance while maintaining security and privacy.

%prep
%autosetup

%build
%py3_build

%install
%py3_install

# Install man page
install -D -m 644 packaging/noct.1 %{buildroot}%{_mandir}/man1/noct.1

# Install shell completions
install -D -m 644 packaging/completions/noct.bash %{buildroot}%{_datadir}/bash-completion/completions/noct
install -D -m 644 packaging/completions/noct.zsh %{buildroot}%{_datadir}/zsh/site-functions/_noct
install -D -m 644 packaging/completions/noct.fish %{buildroot}%{_datadir}/fish/vendor_completions.d/noct.fish

%files
%license LICENSE
%doc README.md
%{_bindir}/noct
%{python3_sitelib}/noct/
%{python3_sitelib}/nocthare-*.egg-info/
%{_mandir}/man1/noct.1*
%{_datadir}/bash-completion/completions/noct
%{_datadir}/zsh/site-functions/_noct
%{_datadir}/fish/vendor_completions.d/noct.fish

%changelog
* Wed Jan 01 2026 Nocthare Team <team@nocthare.dev> - 0.9.0-1
- Initial release
- Plan→Preview→Apply workflow
- Policy engine with scopes and budgets
- Sandbox execution support (bwrap, firejail, docker)
- Structured audit logging with redaction
- Checkpoint/rollback management
- Local-first LLM provider abstraction
