FROM python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS builder
COPY requirements.txt /build/requirements.txt
RUN python -m pip --disable-pip-version-check install --no-cache-dir --require-hashes --only-binary=:all: --no-deps -r /build/requirements.txt
COPY lexground/ /usr/local/lib/python3.13/site-packages/lexground/

# Assemble a standalone reader. TLS, database clients and pip are build/host concerns.
# Copy whole Debian runtime libraries, their notices and matching package records.
RUN set -eu; \
    mkdir -p /worker/usr/local/bin /worker/usr/local/lib /worker/usr/bin \
        /worker/var/lib/dpkg /worker/etc /worker/tmp; \
    set -- libc6 libgcc-s1 libstdc++6 libffi8 libbz2-1.0 liblzma5 libzstd1 zlib1g \
        libuuid1 libmd0 libselinux1 libpcre2-8-0; \
    dpkg-query -L "$@" > /build/files; \
    sed -n -E '/^\/(usr\/)?lib(64)?\//p; /\/copyright$/p' /build/files > /build/runtime-files; \
    tar --no-recursion -cf /build/libs.tar -T /build/runtime-files; \
    tar -xf /build/libs.tar -C /worker; \
    ln -s usr/lib /worker/lib; \
    if [ -L /lib64 ]; then ln -s usr/lib64 /worker/lib64; fi; \
    cp -L /etc/os-release /worker/etc/; \
    cp /usr/bin/dpkg-query /worker/usr/bin/; \
    cp -a --parents /usr/share/doc/dpkg/copyright /usr/share/doc/base-files/copyright /worker; \
    dpkg-query --status base-files dpkg "$@" > /worker/var/lib/dpkg/status; \
    cp /usr/local/bin/python3.13 /worker/usr/local/bin/python; \
    cp -a /usr/local/lib/libpython3.13.so.1.0 /worker/usr/local/lib/; \
    cp -a /usr/local/lib/python3.13 /worker/usr/local/lib/; \
    cd /worker/usr/local/lib/python3.13; \
    rm -f lib-dynload/_hashlib.*.so lib-dynload/_ssl.*.so lib-dynload/_sqlite3.*.so; \
    rm -r site-packages/pip site-packages/pip-*.dist-info ensurepip

FROM scratch
COPY --from=builder /worker/ /
ENV PATH=/usr/local/bin:/usr/bin
ENV LD_LIBRARY_PATH=/usr/local/lib
WORKDIR /tmp
USER 65532:65532
ENTRYPOINT ["python", "-I", "-B", "-m", "lexground.pdf_worker"]
