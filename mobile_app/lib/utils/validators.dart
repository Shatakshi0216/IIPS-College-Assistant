/// Shared form validators for authentication and registration.

final RegExp _strictEmailRegex = RegExp(
  r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$',
);

/// Validates an email address strictly (no spaces, consecutive dots, or 1-char TLDs).
String? validateStrictEmail(String? value) {
  if (value == null || value.trim().isEmpty) {
    return 'Please enter your email address';
  }
  final trimmed = value.trim();
  if (RegExp(r'\s').hasMatch(trimmed)) {
    return 'Email cannot contain spaces';
  }
  if (trimmed.contains('..') ||
      trimmed.startsWith('.') ||
      trimmed.contains('@.') ||
      trimmed.contains('.@')) {
    return 'Enter a valid email address';
  }
  if (!_strictEmailRegex.hasMatch(trimmed)) {
    return 'Enter a valid email (e.g. name@iips.ac.in)';
  }
  return null;
}

/// Validates mandatory college roll number / enrollment ID.
String? validateRollNumber(String? value) {
  if (value == null || value.trim().isEmpty) {
    return 'Roll number is mandatory';
  }
  final trimmed = value.trim();
  if (trimmed.length < 2) {
    return 'Enter a valid roll number (min 2 characters)';
  }
  return null;
}
