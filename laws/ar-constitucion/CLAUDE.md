# Constitución argentina

Criterios propios de esta ley. Los generales están en el [CLAUDE.md](../../CLAUDE.md) del
proyecto.

- `v<año>` y una release marcan cada texto aprobado por una convención, además del de 1853.
- `golpe-<año>` marca el último commit antes de cada golpe de Estado.
- Los actos de los gobiernos de facto son propuestas integradas, con un comentario
  `imposicion`. Van en `actos-de-facto/` si no dan otro texto a un artículo.
- Un acto que suspende un artículo o lo declara inaplicable no lo edita. Lo dice su página.
- Lo que deja de regir sin que nadie lo decida es `caducidad`, sin comentarios.
- Sin texto oficial, la ficha va en `propuestas/<id>.md`, o en `actos-de-facto/` si se
  aplicó. Lleva la etiqueta `texto-pendiente`.
- `por-verificar` marca un dato dudoso. La descripción dice cuál.
- Los tratados con jerarquía constitucional no se cargan: no cambian el texto. La
  descripción de la reforma de 1994 los nombra.
- Cada texto conserva la ortografía de su fuente. La actualizan la reforma de 1949 y la
  Ley 24.430.
