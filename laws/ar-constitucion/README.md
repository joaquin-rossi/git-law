# Constitución argentina

La historia de la Constitución argentina en git, desde 1853.

- `main` es lo que se aplicaba en cada momento, legítimo o no.
- Cada reforma es un pull request. Las decisiones están en los comentarios. Las que
  no prosperaron se cierran sin integrar.
- Los estatutos de los gobiernos de facto están en `actos-de-facto/` mientras rigieron.
- Cada texto que aprobó una convención es una release. Los tags `golpe-<año>` marcan el
  último texto antes de cada golpe.

```sh
git log main
git diff v1957 v1994
```

Los commits anteriores a 1970 llevan fecha de 1970, porque git no acepta otras.
La fecha real está en el mensaje.

Los textos se copian de la fuente citada, con sus erratas. No es un repositorio
oficial. Se genera con [git-law](https://github.com/joaquin-rossi/git-law): las
correcciones van ahí.
