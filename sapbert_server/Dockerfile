# SapBERT matching service. Stage 1 exports SapBERT and the MedCPT cross-encoder (the reranker) to int8 ONNX (needs
# torch, thrown away afterwards); stage 2 is the small runtime image (onnxruntime + tokenizers + numpy, ~110 MB each).
# index/anking_index.npz (from build_index.py, ~45 MB, not in git) goes in if present: the service then compares each
# card with all of AnKing; without it, it only re-ranks the shortlists the add-on sends.
FROM python:3.12-slim AS export
RUN pip install --no-cache-dir torch==2.15.0 \
 && pip install --no-cache-dir transformers==5.23.0 onnx==1.23.2 onnxruntime==1.32.0
COPY export_onnx.py /build/
RUN python /build/export_onnx.py /model && python /build/export_onnx.py --medcpt /medcpt

FROM python:3.12-slim
RUN pip install --no-cache-dir onnxruntime==1.32.0 tokenizers==0.23.3 numpy==2.5.5
COPY --from=export /model /app/model
COPY --from=export /medcpt /app/medcpt
COPY app.py /app/
COPY index/ /app/index/
ENV MODEL_DIR=/app/model MEDCPT_DIR=/app/medcpt PORT=8080
EXPOSE 8080
USER nobody
CMD ["python", "/app/app.py"]
