# SapBERT matching service. Stage 1 exports SapBERT and the MedCPT cross-encoder (the reranker) to int8 ONNX (needs
# torch, thrown away afterwards); stage 2 is the small runtime image (onnxruntime + tokenizers + numpy, ~110 MB each).
# index/anking_index.npz (from build_index.py, ~45 MB, not in git) goes in if present: the service then compares each
# card with all of AnKing; without it, it only re-ranks the shortlists the add-on sends.
# Docling (docling_parse.py, POST /parse) reads lecture PDFs for "Filter AnKing subdeck by lectures": CPU-only PyTorch
# plus its layout and TableFormer models (~670 MB), downloaded here because the container has no internet.
FROM python:3.12-slim AS export
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir transformers==5.23.0 onnx==1.23.2 onnxruntime==1.32.0
COPY export_onnx.py /build/
RUN python /build/export_onnx.py /model && python /build/export_onnx.py --medcpt /medcpt

FROM python:3.12-slim
RUN pip install --no-cache-dir onnxruntime==1.32.0 tokenizers==0.23.3 numpy==2.5.5
RUN pip install --no-cache-dir torch==2.15.0 torchvision==0.29.2 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir docling==2.154.0 \
 && HF_HUB_DISABLE_XET=1 docling-tools models download layout tableformer -o /app/docling_models
COPY --from=export /model /app/model
COPY --from=export /medcpt /app/medcpt
COPY app.py docling_parse.py /app/
COPY index/ /app/index/
ENV MODEL_DIR=/app/model MEDCPT_DIR=/app/medcpt PORT=8080 \
    DOCLING_ARTIFACTS_PATH=/app/docling_models HF_HUB_OFFLINE=1 HF_HOME=/tmp/hf OMP_NUM_THREADS=2
EXPOSE 8080
USER nobody
CMD ["python", "/app/app.py"]
