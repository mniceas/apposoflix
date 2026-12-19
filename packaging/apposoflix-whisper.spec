# Só o programa whisper-cli, que o ApposoFlix usa para gerar legenda pelo áudio (o Fedora traz só a biblioteca).
# Mesma versão do Flatpak: ao mudar aqui, mudar também em io.github.mniceas.ApposoFlix.yml.
%global tag v1.9.6
# os programas do Vulkan são gerados na compilação e não combinam com LTO
%global _lto_cflags %{nil}
%global debug_package %{nil}
# sem o caminho da pasta de quem compilou dentro do programa
%undefine _annotated_build
%global optflags %{__global_compiler_flags} -m64 -march=x86-64 -mtune=generic -g0 -ffile-prefix-map=%{_builddir}=.

Name:           apposoflix-whisper
Version:        1.9.6
Release:        1%{?dist}
Summary:        whisper.cpp command line transcriber (Vulkan) for ApposoFlix
License:        MIT
URL:            https://github.com/ggml-org/whisper.cpp
Source0:        %{url}/archive/%{tag}/whisper.cpp-%{version}.tar.gz
ExclusiveArch:  x86_64

BuildRequires:  cmake
BuildRequires:  ninja-build
BuildRequires:  gcc-c++
BuildRequires:  glslc
BuildRequires:  vulkan-headers
BuildRequires:  vulkan-loader-devel
BuildRequires:  spirv-headers-devel

%description
The whisper-cli program from whisper.cpp, built with Vulkan so it runs on AMD,
Intel and NVIDIA GPUs (or on the CPU). ApposoFlix uses it to create subtitles
from the audio. The speech model is not included: ApposoFlix downloads it once.

%prep
%autosetup -n whisper.cpp-%{version}

%build
# O rpmbuild define SOURCE_DATE_EPOCH, e aí o ggml desliga até o AVX: sem placa de vídeo ficaria lento demais.
# Este é o conjunto padrão do projeto (processadores de 2013 em diante).
%cmake -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_VULKAN=ON -DGGML_NATIVE=OFF \
    -DGGML_SSE42=ON -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_BMI2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON -DWHISPER_BUILD_SERVER=OFF -DWHISPER_SDL2=OFF
%cmake_build --target whisper-cli

%install
install -Dm755 $(find %{_vpath_builddir} -name whisper-cli -type f) %{buildroot}%{_bindir}/whisper-cli

%check
VK_DRIVER_FILES=/nonexistent %{buildroot}%{_bindir}/whisper-cli --help >/dev/null 2>&1

%files
%license LICENSE
%{_bindir}/whisper-cli

%changelog
* Sat Dec 19 2026 Matheus Nicéas - 1.9.6-1
- Primeira versão do pacote
