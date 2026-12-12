"""stack the real reference above a rendered still at the same width. python stack.py <still> <out.jpg>"""
import sys, cv2
im = cv2.imread(sys.argv[1]); im = cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA)
ref = cv2.imread("D:/hackstage/data/work/ref_beach.jpg"); ref = cv2.resize(ref, (1920, int(ref.shape[0] * 1920 / ref.shape[1])), interpolation=cv2.INTER_AREA)
st = cv2.vconcat([ref, im]); st = cv2.resize(st, (1280, int(st.shape[0] * 1280 / 1920)), interpolation=cv2.INTER_AREA)
cv2.imwrite(sys.argv[2], st, [cv2.IMWRITE_JPEG_QUALITY, 85])
