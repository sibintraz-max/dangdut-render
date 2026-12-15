# dangdut-render

Parallel render pipeline for nostalgic dangdut album videos, run on
GitHub Actions.

## How a render runs

1. A job package is uploaded as a release asset named
   `package.tar.gz` under a one-off tag. The package contains
   `video/playlist.json`, `video/audio/NN.mp3`,
   `scenes/scene-NN.webp`, and `scenes/coords*.json`.
2. The **Render video** workflow is dispatched with that tag.
3. Scene loops and audio spectrums render in parallel matrix shards
   (5 by default), using the locked visual parameters in
   `scripts/render_loop.py` and real rain footage layers prepared
   from the Pexels sources in `assets/rain-src/`.
4. The assemble job builds the full 1920x1080 album video with
   `scripts/make_video.py` and uploads it as the `final-video`
   artifact with 1-day retention.
5. The package release and artifacts are deleted as soon as the
   result has been collected. The **Cleanup render content**
   workflow also runs every 6 hours and deletes any artifact or
   package release older than 24 hours.

Rain footage: Pexels 36344044 (outside rain) and Pexels 15161525
(glass drops), free license.
