# Constitución uruguaya

La historia de la Constitución uruguaya en git, desde 1830.

- `main` es lo que se aplicaba en cada momento, legítimo o no.
- Cada reforma es un pull request. La votación está en los comentarios. Las
  rechazadas se cierran sin integrar y las que están en marcha son borradores.
- Cada versión es una release. Los tags `golpe-1933`, `golpe-1942` y
  `golpe-1973` marcan el último texto antes de cada golpe.

```sh
git log main
git diff v1967 v2004
```

Los commits anteriores a 1970 llevan fecha de 1970, porque git no acepta otras.
La fecha real está en el mensaje.

Los textos se copian de la fuente citada, con sus erratas. No es un repositorio
oficial. Se genera con [git-law](https://github.com/joaquin-rossi/git-law): las
correcciones van ahí.
