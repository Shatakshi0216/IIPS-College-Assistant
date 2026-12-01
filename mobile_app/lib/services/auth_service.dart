/// ==============================================================================
/// FILE: lib/services/auth_service.dart
/// PURPOSE: Authentication service handling Login, Registration, Session persistence,
///          and JWT token storage using SharedPreferences.
/// ==============================================================================

import 'dart:convert';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import '../config/api_config.dart';
import '../models/user_model.dart';

class AuthService {
  static const String _tokenKey = 'jwt_token';
  static const String _userKey = 'user_data';

  String _extractErrorMessage(dynamic detail, String fallback) {
    if (detail == null) return fallback;
    if (detail is String) return detail;
    if (detail is List && detail.isNotEmpty) {
      final msgs = detail
          .map((item) => item is Map && item['msg'] != null ? item['msg'].toString() : item.toString())
          .toList();
      if (msgs.isNotEmpty) return msgs.join('\n');
    }
    return fallback;
  }

  /// Performs user login via JSON payload
  Future<Map<String, dynamic>> login(String email, String password) async {
    try {
      final response = await http.post(
        Uri.parse(ApiConfig.loginUrl),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'email': email.trim(),
          'password': password,
        }),
      );

      final data = jsonDecode(response.body);

      if (response.statusCode == 200) {
        final token = data['access_token'];
        await saveToken(token);

        // Fetch full user profile
        final user = await fetchCurrentUser();
        if (user == null) {
          await logout();
          return {
            'success': false,
            'message': 'Session expired or access is no longer active.'
          };
        }
        return {'success': true, 'token': token, 'user': user};
      } else {
        return {
          'success': false,
          'message': _extractErrorMessage(
            data['detail'],
            'Login failed. Please check your credentials.',
          ),
        };
      }
    } catch (e) {
      return {'success': false, 'message': 'Network error: $e'};
    }
  }

  /// Registers a new student or faculty account
  Future<Map<String, dynamic>> register({
    required String email,
    required String password,
    required String fullName,
    required String role,
    Map<String, dynamic>? studentProfile,
    Map<String, dynamic>? facultyProfile,
  }) async {
    try {
      final payload = {
        'email': email.trim(),
        'password': password,
        'full_name': fullName.trim(),
        'role': role.toLowerCase(),
        'student_profile': studentProfile,
        'faculty_profile': facultyProfile,
      };

      final response = await http.post(
        Uri.parse(ApiConfig.registerUrl),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(payload),
      );

      final data = jsonDecode(response.body);

      if (response.statusCode == 201) {
        // Automatically login the user after registration
        return await login(email, password);
      } else {
        return {
          'success': false,
          'message': _extractErrorMessage(data['detail'], 'Registration failed.'),
        };
      }
    } catch (e) {
      return {'success': false, 'message': 'Network error: $e'};
    }
  }

  /// Fetches authenticated user's profile details from /api/v1/auth/me
  Future<UserModel?> fetchCurrentUser() async {
    final token = await getToken();
    if (token == null) return null;

    try {
      final response = await http.get(
        Uri.parse(ApiConfig.meUrl),
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer $token',
        },
      );

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        final user = UserModel.fromJson(data);
        if (user.isExpiredGraduated) {
          await logout();
          return null;
        }
        await saveUser(user);
        return user;
      } else if (response.statusCode == 401 || response.statusCode == 403) {
        await logout();
        return null;
      }
    } catch (e) {
      // Return cached user only if still valid and not expired
      final cached = await getCachedUser();
      if (cached != null && cached.isExpiredGraduated) {
        await logout();
        return null;
      }
      return cached;
    }
    return null;
  }

  /// Admin: fetches all enrolled students for semester increment management
  Future<Map<String, dynamic>> getAdminStudents() async {
    final token = await getToken();
    if (token == null) {
      return {'success': false, 'message': 'Not authenticated'};
    }
    try {
      final response = await http.get(
        Uri.parse(ApiConfig.adminStudentsUrl),
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer $token',
        },
      );
      final data = jsonDecode(response.body);
      if (response.statusCode == 200 && data is List) {
        final students = data.map((j) => AdminStudentItem.fromJson(j)).toList();
        return {'success': true, 'students': students};
      }
      return {
        'success': false,
        'message': _extractErrorMessage(
          data is Map ? data['detail'] : null,
          'Failed to load students.',
        ),
      };
    } catch (e) {
      return {'success': false, 'message': 'Network error: $e'};
    }
  }

  /// Admin: increments semester for all active students except [excludedUserIds]
  Future<Map<String, dynamic>> incrementSemesters(List<int> excludedUserIds) async {
    final token = await getToken();
    if (token == null) {
      return {'success': false, 'message': 'Not authenticated'};
    }
    try {
      final response = await http.post(
        Uri.parse(ApiConfig.adminIncrementSemesterUrl),
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer $token',
        },
        body: jsonEncode({'excluded_user_ids': excludedUserIds}),
      );
      final data = jsonDecode(response.body);
      if (response.statusCode == 200) {
        return {'success': true, 'data': data};
      }
      return {
        'success': false,
        'message': _extractErrorMessage(
          data is Map ? data['detail'] : null,
          'Semester increment failed.',
        ),
      };
    } catch (e) {
      return {'success': false, 'message': 'Network error: $e'};
    }
  }

  /// Token & User Persistence
  Future<void> saveToken(String token) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_tokenKey, token);
  }

  Future<String?> getToken() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_tokenKey);
  }

  Future<void> saveUser(UserModel user) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_userKey, jsonEncode(user.toJson()));
  }

  Future<UserModel?> getCachedUser() async {
    final prefs = await SharedPreferences.getInstance();
    final userStr = prefs.getString(_userKey);
    if (userStr != null) {
      try {
        return UserModel.fromJson(jsonDecode(userStr));
      } catch (_) {}
    }
    return null;
  }

  Future<void> logout() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_tokenKey);
    await prefs.remove(_userKey);
  }

  Future<bool> isLoggedIn() async {
    final token = await getToken();
    return token != null && token.isNotEmpty;
  }
}
