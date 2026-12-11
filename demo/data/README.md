# Demo data

`Isb-DEMO.xml` and `rsa_public.pem` are copies, byte for byte, of the files of the same name in
`NetLicensingClient-demo/src/main/resources/` of the Java client
(https://github.com/Labs64/NetLicensingClient-java, Apache License 2.0, like this project). They are the same
files as in `tests/fixtures/xmldsig/` (see the README there).

`Isb-DEMO.xml` is a signed validation response; `rsa_public.pem` is the vendor public key that verifies it. The
response's `ttl` expired on 2020-12-28, so `offline-validate` verifies the signature and also reports that the
result is stale. Only the public key is shipped here.

The private half of this key pair has been published, so anyone can sign a file that it accepts. Use it to
try out `offline-validate` only; never trust it in your own application.
