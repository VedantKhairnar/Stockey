// A small, dependency-free ridge regression: closed-form solve, no external ML
// library needed for a model this size (a handful of standardized features).
// Kept honest rather than fancy: chronological train/validation split (never a
// random shuffle, which would leak future rows into training), a tiny grid search
// over the regularization strength scored on the held-out slice, and the reported
// accuracy always comes from the exact model that makes the live prediction.

export type FitModel = { coefficients: number[]; means: number[]; stds: number[]; yMean: number; lambda: number };

function solveLinearSystem(A: number[][], b: number[]): number[] {
  const n = b.length;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col++) {
    let pivot = col;
    for (let row = col + 1; row < n; row++) if (Math.abs(M[row][col]) > Math.abs(M[pivot][col])) pivot = row;
    [M[col], M[pivot]] = [M[pivot], M[col]];
    if (Math.abs(M[col][col]) < 1e-10) M[col][col] = 1e-10;
    for (let row = 0; row < n; row++) {
      if (row === col) continue;
      const factor = M[row][col] / M[col][col];
      for (let k = col; k <= n; k++) M[row][k] -= factor * M[col][k];
    }
  }
  return M.map((row, i) => row[n] / row[i]);
}

function standardize(X: number[][]) {
  const n = X.length, p = X[0].length;
  const means = Array.from({ length: p }, (_, j) => X.reduce((s, row) => s + row[j], 0) / n);
  const stds = Array.from({ length: p }, (_, j) => Math.sqrt(X.reduce((s, row) => s + (row[j] - means[j]) ** 2, 0) / n) || 1);
  const Z = X.map(row => row.map((v, j) => (v - means[j]) / stds[j]));
  return { Z, means, stds };
}

function fitRidge(X: number[][], y: number[], lambda: number): FitModel {
  const { Z, means, stds } = standardize(X);
  const yMean = y.reduce((a, b) => a + b, 0) / y.length;
  const yc = y.map(v => v - yMean);
  const p = Z[0].length;
  const XtX = Array.from({ length: p }, (_, i) => Array.from({ length: p }, (_, j) => Z.reduce((s, row) => s + row[i] * row[j], 0) + (i === j ? lambda : 0)));
  const Xty = Array.from({ length: p }, (_, i) => Z.reduce((s, row, r) => s + row[i] * yc[r], 0));
  const coefficients = solveLinearSystem(XtX, Xty);
  return { coefficients, means, stds, yMean, lambda };
}

export function predict(model: FitModel, x: number[]): number {
  const z = x.map((v, j) => (v - model.means[j]) / model.stds[j]);
  return model.yMean + z.reduce((s, zi, i) => s + zi * model.coefficients[i], 0);
}

export function contributions(model: FitModel, x: number[]): number[] {
  const z = x.map((v, j) => (v - model.means[j]) / model.stds[j]);
  return z.map((zi, i) => zi * model.coefficients[i]);
}

export type ValidatedModel = {
  model: FitModel;
  lambda: number;
  validation: { sampleSize: number; directionalAccuracy: number; mae: number };
};

const LAMBDA_GRID = [0.5, 2, 8, 24, 64];
// How many genuinely independent (non-overlapping) validation windows we'd like to
// see before trusting the accuracy estimate at full strength. Kept deliberately
// modest -- for long horizons there just isn't much independent history available
// from a few years of daily bars, and pretending otherwise would be dishonest.
export const TARGET_INDEPENDENT_SAMPLES = 8;

// Chronological split: train on the earlier slice, validate on the later slice, and
// return the model FIT ON THE TRAIN SLICE ONLY so the reported validation accuracy
// describes the exact coefficients used for the live prediction (not a different
// model refit on all the data, which would make the accuracy number a fiction).
//
// `validationStride` (the horizon length in trading days) matters more than it looks:
// consecutive rows target overlapping forward-return windows (a 30-day-ahead return
// computed at day t and at day t+1 share 29 of those 30 days), so scoring every row
// as if it were an independent trial systematically overstates the sample size and
// can make accuracy on pure noise look anywhere from 0% to 100% by chance. Only
// every `validationStride`-th row is actually non-overlapping; that subset is what
// gets scored and reported, even though the full (overlapping) slice is still used
// to pick the regularization strength, where using more data is legitimately better.
export function fitWithWalkForwardValidation(X: number[][], y: number[], validationStride: number): ValidatedModel {
  const n = X.length;
  const minTrainSize = 60;
  // A short-horizon stride (e.g. 1D, where consecutive rows don't overlap at all)
  // shouldn't be penalized down to a tiny validation slice just because a long
  // horizon needs one enlarged -- take whichever is bigger, then clamp to what the
  // data can actually support once training gets its share.
  const defaultValSize = Math.max(5, Math.min(40, Math.floor(n * 0.25)));
  let valSize = Math.max(defaultValSize, TARGET_INDEPENDENT_SAMPLES * validationStride);
  valSize = Math.min(valSize, Math.max(5, n - minTrainSize));
  const splitAt = n - valSize;
  const trainX = X.slice(0, splitAt), trainY = y.slice(0, splitAt);
  const valX = X.slice(splitAt), valY = y.slice(splitAt);

  let best: { model: FitModel; lambda: number; mae: number } | undefined;
  for (const lambda of LAMBDA_GRID) {
    const model = fitRidge(trainX, trainY, lambda);
    const errors = valX.map((x, i) => Math.abs(predict(model, x) - valY[i]));
    const mae = errors.reduce((a, b) => a + b, 0) / errors.length;
    if (!best || mae < best.mae) best = { model, lambda, mae };
  }
  const chosen = best as { model: FitModel; lambda: number; mae: number };

  const independentIdx: number[] = [];
  for (let i = valX.length - 1; i >= 0; i -= validationStride) independentIdx.unshift(i);
  const indepX = independentIdx.map(i => valX[i]), indepY = independentIdx.map(i => valY[i]);
  const directionalHits = indepX.filter((x, i) => Math.sign(predict(chosen.model, x)) === Math.sign(indepY[i])).length;
  const indepErrors = indepX.map((x, i) => Math.abs(predict(chosen.model, x) - indepY[i]));
  const indepMae = indepErrors.reduce((a, b) => a + b, 0) / indepErrors.length;

  return {
    model: chosen.model,
    lambda: chosen.lambda,
    validation: { sampleSize: indepX.length, directionalAccuracy: directionalHits / indepX.length, mae: indepMae },
  };
}
