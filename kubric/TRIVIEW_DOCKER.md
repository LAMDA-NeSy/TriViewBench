# TriViewBench rendering with Docker

Run these commands from the release root on a Linux host with Docker and Bash. The wrapper mounts the bundled Kubric checkout at `/kubric`, where the scene generator locates the KuBasic assets.

## Render all four levels

Run each level separately so the QA script can read one metadata file per level. To generate into a fresh directory, copy `project/configs/L1_new.yaml`, edit `output_dir`, and pass the new file to `--config`.

```bash
cd kubric
for level in 1 2 3 4; do
  bash run_kubric_docker.sh python3 project/multiview.py \
    --config project/configs/L1_new.yaml --levels "$level"
done
python3 project/qa.py
```

If you changed `output_dir`, put the four generated metadata files under `project/output/lowhigh/` before invoking `qa.py`. The Docker wrapper accepts `KUBRIC_IMAGE` to select an image tag or digest.
