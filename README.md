# Catalogue communautaire de shaders VKtory

[Index public sur GitHub Pages](https://firefloc.github.io/vktory-shader-index/)

Chaque fichier contient des identifiants de pipelines. VKtory utilise ses propres données locales
pour préparer les pipelines correspondant à la version exacte du jeu. L'index est public et sa
lecture ne demande aucun compte.

## Télécharger dans VKtory

Dans l’overlay **Shaders**, choisir **Download index**. **Auto download** vérifie l’index au démarrage.
Le lanceur utilise ce catalogue par défaut. Pour préciser son adresse dans `vktory.conf` :

```sh
VKTORY_SHADER_INDEX_DOWNLOAD_BASE=https://firefloc.github.io/vktory-shader-index
```

La clé de recherche réunit le Title ID Xbox et le BLAKE3 de l’exécutable.

## Proposer des clés

Si la connexion GitHub est disponible dans votre build de VKtory, choisir **GitHub: Connect** dans
**Shaders**, puis saisir sur [GitHub](https://github.com/login/device) le code montré par le jeu.
Choisir **Upload discoveries** pour envoyer les clés en attente, ou **Auto upload** pour les
proposer automatiquement. Une proposition crée une issue publique sous votre compte. Le titre
du jeu est représenté par son identifiant et l’empreinte de sa version. Le téléchargement public
reste disponible sans compte.

Le parcours par export offre la même revue avant publication.

1. Dans l'overlay **Shaders**, choisir **Export index** après avoir joué. Avec la configuration
   par défaut, le fichier est dans `$VKTORY_DATA/vktory-tux-amd/shader-index/export.json`.
2. Créer un fork de ce dépôt et travailler sur une branche dédiée. Si le couple
   `title_id` / `build` est absent de `builds.json`, demander son inscription aux mainteneurs
   dans le [formulaire GitHub](https://github.com/firefloc/vktory-shader-index/issues/new?template=register-build.yml).
3. Depuis le fork, exécuter `python3 catalogue.py merge /chemin/vers/export.json`.
   L'outil fusionne les nouvelles clés avec les clés publiques et génère le sommaire.
4. Exécuter `python3 catalogue.py check`, puis ouvrir une pull request avec les deux fichiers
   générés dans `docs/`. Indiquer brièvement les zones parcourues si cela aide la revue.

Une contribution demande un compte GitHub. Le catalogue fusionne uniquement les clés attestées par une machine de vérification pour le même build. Une modification de
`builds.json` fait l'objet d'une revue distincte par les mainteneurs. Une fusion sur `main`
déclenche la publication Pages. Le workflow de validation a un accès en lecture et ne
possède aucun secret de publication.

N'inclure que le manifeste VKtory avec ses quatre champs `version`, `title_id`, `build` et
`keys`. Les fichiers de jeu, shaders compilés, caches, captures, sauvegardes et journaux
n'ont pas leur place dans les contributions.

## Examiner un envoi du jeu

Vérifier que le build est inscrit dans `builds.json`. Exporter le lot candidat dans un dossier
privé en reprenant le SHA-256 de l’issue. Le contenu doit correspondre à cette empreinte.

```bash
python3 catalogue.py candidate-issue NUMERO --sha256 EMPREINTE --output /chemin/prive/proposition.json
```

### Certification et fusion du catalogue

Sur une machine de vérification, exécuter VKtory sur le même build. Le compagnon sélectionne
seulement les clés proposées dont la création du pipeline a réussi pendant une demande de dessin
ou de calcul locale. Les clés non retrouvées restent candidates. Aucun fichier de jeu,
cache ou journal de session n’est envoyé au dépôt.

Depuis le checkout VKtory, certifier le lot candidat par rapport à des sessions locales
terminées. Répéter `--run-dir` pour réunir plusieurs parcours sur le même build.

```bash
python3 tools/shader-index.py certify --candidate /chemin/prive/proposition.json \
  --run-dir /chemin/prive/session/community --output /chemin/prive/confirmes.json
```

Dans le dépôt du catalogue, préparer un commit unique sur le `main` courant avec
`python3 catalogue.py merge /chemin/prive/confirmes.json` et ouvrir la PR avec `Closes #NUMERO` si le lot est entièrement confirmé. Le vérificateur peut
ensuite lancer la fusion avec le même SHA, sans approbation manuelle des clés.

```bash
signature=$(python3 merge_index.py sign "$pr" "$base" "$head" \
  --confirmed /chemin/prive/confirmes.json --signing-key /chemin/prive/cle-verificateur)
gh workflow run merge-index.yml --repo firefloc/vktory-shader-index --ref main \
  -f "pull_request=$pr" -f "certified_head=$head" -f "signature=$signature"
```

L’attestation signée couvre le dépôt, la PR, la base, le commit, le build et toutes les clés
ajoutées. GitHub utilise le registre des clés publiques de confiance. La clé privée reste
sur la machine de vérification. La fusion accepte les ajouts pour un build enregistré
et son sommaire généré. Un changement de base demande un nouveau commit et une nouvelle
attestation. Une fois la fusion vérifiée, GitHub Pages reconstruit le site. Les inscriptions
de builds et les changements de code suivent le parcours de PR habituel.

Licence GPL-3.0. Le format v1 est celui du projet VKtory Tux AMD.
