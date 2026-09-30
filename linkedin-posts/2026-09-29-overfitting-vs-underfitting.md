---
date: 2026-09-29
type: concept
topic: Overfitting vs underfitting (bias-variance tradeoff)
status: draft
---
Your model scored 99% in training and 62% in production. What happened?

It overfit. This is one of the most important ideas in Machine Learning, and one of the most common interview questions.

🔹 Underfitting (high bias)
The model is too simple to capture the pattern. It performs poorly on both training and test data.
Example: fitting a straight line to clearly curved data.

🔹 Overfitting (high variance)
The model memorizes the training data, noise included. Training performance looks great, but it fails on new data.
Example: a very deep decision tree that learns every outlier.

🔹 The goal: generalization
We want a model that is complex enough to learn the real signal, but simple enough to ignore the noise.

How to fix overfitting:
1. Get more (and cleaner) data
2. Use cross-validation, not just one train/test split
3. Add regularization (L1/L2, dropout)
4. Simplify the model (fewer features, shallower trees)
5. Use early stopping

How to fix underfitting:
1. Use a more expressive model
2. Engineer better features
3. Reduce regularization

The key habit: always compare training vs validation performance. The gap between them tells you which problem you have.

Beginners: which one have you run into most in your projects?

#MachineLearning #DataScience #AI #Python #DeepLearning

---
Sources: none (core concept)
