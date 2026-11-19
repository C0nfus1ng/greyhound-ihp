{
  buildPythonPackage,
  fetchPypi,
  setuptools,
  cmake,
  zlib,
  textx,
  cffi,
}:
let
  self = buildPythonPackage {
    pname = "pylibfst";
    version = "0.2.1";
    pyproject = true;

    src = fetchPypi {
        pname = "pylibfst";
        version = "0.2.1";
        hash = "sha256-+re66GyxMcm+dnF9C62/p52BpT9pyEq+DKeJBzKMHBQ=";
    };

    dontUseCmakeConfigure = true;

    build-system = [
        setuptools
    ];

    nativeBuildInputs = [
        cmake
    ];

    buildInputs = [
        zlib
    ];

    dependencies = [
        textx
        cffi
    ];
  };
in
self
