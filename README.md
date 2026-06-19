# Hash Avalanche Benchmark

Project ini mendukung makalah **Analisis Perbandingan Avalanche Effect dan Waktu Eksekusi pada Algoritma MD5 dan SHA-256 Berdasarkan Variasi Ukuran File Input**.

Program utama ada di `main.py`. Script menjalankan dua eksperimen:

- Avalanche effect: satu bit file input dibalik, lalu dihitung berapa bit digest yang berubah.
- Waktu eksekusi: MD5 dan SHA-256 diuji pada 4 ukuran file input: 1 KB, 100 KB, 1 MB, dan 10 MB.

Pembeda dari referensi Raga: referensi tersebut memakai satu string pendek statis, sedangkan project ini memakai variasi ukuran file untuk menyimulasikan skenario yang lebih dekat dengan penggunaan nyata. Selain avalanche effect, project ini juga mengukur waktu eksekusi sehingga pembahasan dapat masuk ke trade-off keamanan dan beban komputasi.

Semua dibuat dengan Python standard library, jadi tidak perlu instalasi package tambahan.

## Cara Menjalankan

```bash
python3 main.py
```

Output akan dibuat di folder `results/`.

Untuk eksperimen lebih cepat:

```bash
python3 main.py --samples 2 --flips-per-sample 4 --timing-runs 3 --target-seconds 0.03
```

Untuk validasi fungsi dasar:

```bash
python3 main.py --self-test
```

## Output Penting

- `results/avalanche_raw.csv`: data detail setiap pembalikan bit.
- `results/avalanche_summary.csv`: statistik avalanche MD5 dan SHA-256.
- `results/timing_raw.csv`: data detail benchmark waktu eksekusi.
- `results/timing_summary.csv`: statistik waktu eksekusi.
- `results/avalanche_mean.svg`: grafik rata-rata avalanche effect.
- `results/execution_time.svg`: grafik waktu eksekusi per hash.
- `results/throughput.svg`: grafik throughput.

## Parameter Utama

```bash
python3 main.py \
  --seed 4020 \
  --samples 5 \
  --file-sizes 1024,102400,1048576,10485760 \
  --flips-per-sample 8 \
  --timing-runs 5
```

Nilai seed membuat file uji deterministik, sehingga hasil dapat direproduksi. Angka benchmark waktu tetap dapat sedikit berubah antar mesin dan antar run karena kondisi CPU, sistem operasi, dan proses lain yang berjalan.

## Catatan Pembahasan Makalah

Nilai avalanche yang mendekati 50% menunjukkan penyebaran perubahan bit yang baik. Namun, avalanche effect bukan satu-satunya ukuran keamanan fungsi hash. MD5 tetap tidak direkomendasikan untuk keamanan modern karena kelemahan kolisi, walaupun hasil avalanche pada eksperimen sederhana bisa terlihat baik. SHA-256 lebih relevan untuk aplikasi kriptografis yang membutuhkan keamanan.
