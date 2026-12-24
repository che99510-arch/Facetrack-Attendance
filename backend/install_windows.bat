@echo off
REM FaceTrack — Windows dependency installer
REM Installs InsightFace + ONNX Runtime with the correct dependency order
REM to avoid numpy/opencv conflicts. No Visual C++ compiler required.

echo [1/5] Upgrading pip...
python -m pip install --upgrade pip -q

echo [2/5] Installing core Django/DRF/Celery dependencies...
python -m pip install -r requirements.txt --ignore-requires-python -q 2>nul

echo [3/5] Installing compatible OpenCV (4.10 supports numpy 2.x)...
python -m pip install opencv-python-headless==4.10.0.84 -q

echo [4/5] Installing numpy 2.x + onnx stack...
python -m pip install numpy==2.0.2 onnx onnxruntime ml_dtypes -q

echo [5/5] Installing InsightFace...
python -m pip install insightface==2.1 -q

echo.
echo Done! Verifying...
python -m pip install scipy scikit-image tqdm -q
python -c "import cv2, numpy, insightface, onnxruntime; print('ALL OK — cv2', cv2.__version__, '/ numpy', numpy.__version__, '/ insightface', insightface.__version__, '/ onnxruntime', onnxruntime.__version__)"
