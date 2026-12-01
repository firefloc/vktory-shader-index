# Catalogue communautaire de shaders VKtory

[Index public sur GitHub Pages](https://firefloc.github.io/vktory-shader-index/)

Chaque fichier contient des identifiants de pipelines. VKtory utilise ses propres données locales
pour préparer les pipelines correspondant à la version exacte du jeu. L'index est public et sa
lecture ne demande aucun compte.

## Télécharger dans VKtory

```bash
./vktory.sh env set VKTORY_SHADER_INDEX_DOWNLOAD_BASE https://firefloc.github.io/vktory-shader-index
```

Dans l'overlay **Shaders**, choisir **Download index**. **Auto-download** permet de vérifier
l'index au démarrage. La clé de recherche réunit le Title ID Xbox et le BLAKE3 de l'exécutable.

## Proposer des clés

1. Dans l'overlay **Shaders**, choisir **Export index** après avoir joué. Avec la configuration
   par défaut, le fichier est dans `$VKTORY_DATA/vktory-tux-amd/shader-index/export.json`.
2. Créer un fork de ce dépôt et travailler sur une branche dédiée. Si le couple
   `title_id` / `build` est absent de `builds.json`, demander son inscription aux mainteneurs
   dans le [formulaire GitHub](https://github.com/firefloc/vktory-shader-index/issues/new?template=register-build.yml).
3. Depuis le fork, exécuter `python3 catalogue.py merge /chemin/vers/export.json`.
   L'outil fusionne les nouvelles clés avec les clés publiques et génère le sommaire.
4. Exécuter `python3 catalogue.py check`, puis ouvrir une pull request avec les deux fichiers
   générés dans `docs/`. Indiquer brièvement les zones parcourues si cela aide la revue.

Une contribution demande un compte GitHub. Les mainteneurs vérifient l'identité de version,
le diff de la liste de clés et le résultat des contrôles avant fusion. Une modification de
`builds.json` fait l'objet d'une revue distincte par les mainteneurs. Une fusion sur `main`
déclenche la publication Pages. Le workflow de validation a un accès en lecture et ne
possède aucun secret de publication.

N'inclure que le manifeste VKtory avec ses quatre champs `version`, `title_id`, `build` et
`keys`. Les fichiers de jeu, shaders compilés, caches, captures, sauvegardes et journaux
n'ont pas leur place dans les contributions.

Licence GPL-3.0. Le format v1 est celui du projet VKtory Tux AMD.
