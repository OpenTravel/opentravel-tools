#!/bin/sh
set -eu
cd "$(dirname "$0")"
modeler_dir=$PWD
compiler_src=${1:?Usage: sh build-compiler.sh /path/to/OTM-DE-Compiler}
compiler_src=$(cd "$compiler_src" && pwd)
compiler_target="$modeler_dir/.cache/legacy"
maven=${OTM_MAVEN:-mvn}
mkdir -p "$compiler_target" "$modeler_dir/.cache/java-home" "$modeler_dir/.cache/java-tmp"
rsync -a --exclude=.git --exclude=target "$compiler_src/" "$compiler_target/"
MAVEN_OPTS="-Duser.home=$modeler_dir/.cache/java-home -Djava.io.tmpdir=$modeler_dir/.cache/java-tmp" \
  "$maven" -B -Dmaven.repo.local="$modeler_dir/.cache/m2" \
  -f "$compiler_target/pom.xml" -pl schema-compiler-cli -am -Dmaven.test.skip=true package
