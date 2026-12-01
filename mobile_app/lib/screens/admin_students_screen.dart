/// ==============================================================================
/// FILE: lib/screens/admin_students_screen.dart
/// PURPOSE: Admin Semester Management screen. Allows Admin to view students,
///          select year-back/detained students to hold back, increment everyone
///          else's semester, and transition final-semester students into the
///          6-month post-graduation buffer before automatic account deletion.
/// ==============================================================================

import 'package:flutter/material.dart';
import '../models/user_model.dart';
import '../services/auth_service.dart';

class AdminStudentsScreen extends StatefulWidget {
  final UserModel user;

  const AdminStudentsScreen({super.key, required this.user});

  @override
  State<AdminStudentsScreen> createState() => _AdminStudentsScreenState();
}

class _AdminStudentsScreenState extends State<AdminStudentsScreen> {
  final AuthService _authService = AuthService();
  final TextEditingController _searchController = TextEditingController();

  List<AdminStudentItem> _students = [];
  final Set<int> _excludedUserIds = {};
  bool _isLoading = true;
  bool _isIncrementing = false;
  String? _errorMessage;
  String _searchQuery = '';

  @override
  void initState() {
    super.initState();
    _loadStudents();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _loadStudents() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });

    final result = await _authService.getAdminStudents();
    if (!mounted) return;

    if (result['success'] == true) {
      final list = result['students'] as List<AdminStudentItem>;
      setState(() {
        _students = list;
        // Remove excluded IDs that no longer exist
        final activeIds = list.map((s) => s.userId).toSet();
        _excludedUserIds.removeWhere((id) => !activeIds.contains(id));
        _isLoading = false;
      });
    } else {
      setState(() {
        _errorMessage = result['message'] ?? 'Failed to load students.';
        _isLoading = false;
      });
    }
  }

  List<AdminStudentItem> get _filteredStudents {
    if (_searchQuery.trim().isEmpty) return _students;
    final q = _searchQuery.trim().toLowerCase();
    return _students.where((s) {
      return s.fullName.toLowerCase().contains(q) ||
          (s.rollNumber ?? '').toLowerCase().contains(q) ||
          s.branch.toLowerCase().contains(q) ||
          s.email.toLowerCase().contains(q);
    }).toList();
  }

  Future<void> _confirmAndIncrement() async {
    final activeStudents = _students.where((s) => !s.isGraduated).toList();
    if (activeStudents.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No active students available to increment.')),
      );
      return;
    }

    final heldBackList = activeStudents
        .where((s) => _excludedUserIds.contains(s.userId))
        .toList();
    final promotingList = activeStudents
        .where((s) => !_excludedUserIds.contains(s.userId) && !s.isFinalSemester)
        .toList();
    final graduatingList = activeStudents
        .where((s) => !_excludedUserIds.contains(s.userId) && s.isFinalSemester)
        .toList();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Row(
          children: [
            Icon(Icons.trending_up_rounded, color: Colors.blueAccent),
            SizedBox(width: 8),
            Expanded(
              child: Text(
                'Confirm Semester Increment',
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
              ),
            ),
          ],
        ),
        content: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              _summaryLine(
                Icons.arrow_upward,
                Colors.green.shade700,
                '${promotingList.length} student(s) will move to next semester',
              ),
              const SizedBox(height: 8),
              _summaryLine(
                Icons.school_outlined,
                Colors.orange.shade800,
                '${graduatingList.length} final-sem student(s) will enter 6-month buffer (auto-removed after 6 months)',
              ),
              const SizedBox(height: 8),
              _summaryLine(
                Icons.pause_circle_outline,
                Colors.red.shade700,
                '${heldBackList.length} student(s) held back (Year Back)',
              ),
              if (heldBackList.isNotEmpty) ...[
                const SizedBox(height: 12),
                const Text(
                  'Held-back students (not incremented):',
                  style: TextStyle(fontWeight: FontWeight.bold, fontSize: 12),
                ),
                const SizedBox(height: 4),
                ...heldBackList.map(
                  (s) => Text(
                    '• ${s.fullName} (${s.rollNumber ?? "No Roll"}) — Sem ${s.semester}',
                    style: TextStyle(fontSize: 12, color: Colors.grey.shade700),
                  ),
                ),
              ],
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            style: ElevatedButton.styleFrom(
              backgroundColor: Colors.blueAccent,
              foregroundColor: Colors.white,
            ),
            child: const Text('Increment Now'),
          ),
        ],
      ),
    );

    if (confirmed != true || !mounted) return;

    setState(() => _isIncrementing = true);
    final res = await _authService.incrementSemesters(_excludedUserIds.toList());
    if (!mounted) return;
    setState(() => _isIncrementing = false);

    if (res['success'] == true) {
      final data = res['data'] as Map<String, dynamic>;
      _excludedUserIds.clear();
      await _loadStudents();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(data['message'] ?? 'Semesters incremented successfully!'),
          backgroundColor: Colors.green.shade700,
          duration: const Duration(seconds: 4),
        ),
      );
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(res['message'] ?? 'Failed to increment semesters.'),
          backgroundColor: Colors.red.shade700,
        ),
      );
    }
  }

  Widget _summaryLine(IconData icon, Color color, String text) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 18, color: color),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            text,
            style: const TextStyle(fontSize: 13, height: 1.35),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final activeCount = _students.where((s) => !s.isGraduated).length;
    final bufferCount = _students.where((s) => s.isGraduated).length;
    final heldBackCount = _excludedUserIds.length;
    final visible = _filteredStudents;

    return Scaffold(
      backgroundColor: Colors.grey.shade100,
      appBar: AppBar(
        title: const Text(
          'Student & Semester Control',
          style: TextStyle(fontWeight: FontWeight.bold, fontSize: 18),
        ),
        backgroundColor: Colors.white,
        elevation: 0,
        actions: [
          IconButton(
            onPressed: _isLoading ? null : _loadStudents,
            icon: const Icon(Icons.refresh),
            tooltip: 'Refresh Students',
          ),
        ],
      ),
      body: Column(
        children: [
          // Top Action & Info Panel
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                // Stats row
                Row(
                  children: [
                    _statChip('Active: $activeCount', Colors.blue.shade50, Colors.blue.shade800),
                    const SizedBox(width: 8),
                    _statChip('6M Buffer: $bufferCount', Colors.orange.shade50, Colors.orange.shade800),
                    const SizedBox(width: 8),
                    _statChip('Year Back: $heldBackCount', Colors.red.shade50, Colors.red.shade800),
                  ],
                ),
                const SizedBox(height: 12),

                // Search Bar
                TextField(
                  controller: _searchController,
                  onChanged: (v) => setState(() => _searchQuery = v),
                  decoration: InputDecoration(
                    hintText: 'Search by name, roll number, or branch...',
                    prefixIcon: const Icon(Icons.search, size: 20),
                    suffixIcon: _searchQuery.isNotEmpty
                        ? IconButton(
                            icon: const Icon(Icons.clear, size: 18),
                            onPressed: () {
                              _searchController.clear();
                              setState(() => _searchQuery = '');
                            },
                          )
                        : null,
                    isDense: true,
                    contentPadding: const EdgeInsets.symmetric(vertical: 10, horizontal: 12),
                    border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
                    filled: true,
                    fillColor: Colors.grey.shade50,
                  ),
                ),
                const SizedBox(height: 10),

                Text(
                  'Check any student with a Year Back below to exclude them from incrementing.',
                  style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                ),
                const SizedBox(height: 10),

                ElevatedButton.icon(
                  onPressed: (_isLoading || _isIncrementing) ? null : _confirmAndIncrement,
                  icon: _isIncrementing
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2),
                        )
                      : const Icon(Icons.trending_up_rounded),
                  label: Text(
                    _isIncrementing
                        ? 'Incrementing Semesters...'
                        : 'Increment Semester (${activeCount - heldBackCount} Students)',
                    style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15),
                  ),
                  style: ElevatedButton.styleFrom(
                    backgroundColor: Colors.blueAccent,
                    foregroundColor: Colors.white,
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                    elevation: 0,
                  ),
                ),
              ],
            ),
          ),

          // Student List
          Expanded(
            child: _isLoading
                ? const Center(child: CircularProgressIndicator())
                : _errorMessage != null
                    ? Center(
                        child: Padding(
                          padding: const EdgeInsets.all(24),
                          child: Text(
                            _errorMessage!,
                            textAlign: TextAlign.center,
                            style: TextStyle(color: Colors.red.shade700),
                          ),
                        ),
                      )
                    : visible.isEmpty
                        ? Center(
                            child: Text(
                              'No students found.',
                              style: TextStyle(color: Colors.grey.shade600, fontSize: 15),
                            ),
                          )
                        : RefreshIndicator(
                            onRefresh: _loadStudents,
                            child: ListView.builder(
                              padding: const EdgeInsets.all(12),
                              itemCount: visible.length,
                              itemBuilder: (context, idx) {
                                final s = visible[idx];
                                final isHeldBack = _excludedUserIds.contains(s.userId);
                                return _buildStudentCard(s, isHeldBack);
                              },
                            ),
                          ),
          ),
        ],
      ),
    );
  }

  Widget _statChip(String text, Color bg, Color fg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        text,
        style: TextStyle(fontSize: 12, fontWeight: FontWeight.bold, color: fg),
      ),
    );
  }

  Widget _buildStudentCard(AdminStudentItem s, bool isHeldBack) {
    String statusText;
    Color statusBg;
    Color statusFg;

    if (s.isGraduated) {
      final daysLeft = s.accessExpiresAt != null
          ? s.accessExpiresAt!.toUtc().difference(DateTime.now().toUtc()).inDays.clamp(0, 180)
          : 0;
      statusText = '6M Buffer • $daysLeft days left';
      statusBg = Colors.orange.shade50;
      statusFg = Colors.orange.shade900;
    } else if (isHeldBack) {
      statusText = 'Year Back • Stays Sem ${s.semester}';
      statusBg = Colors.red.shade50;
      statusFg = Colors.red.shade800;
    } else if (s.isFinalSemester) {
      statusText = 'Sem ${s.semester} → 6M Buffer';
      statusBg = Colors.amber.shade50;
      statusFg = Colors.amber.shade900;
    } else {
      statusText = 'Sem ${s.semester} → Sem ${s.semester + 1}';
      statusBg = Colors.green.shade50;
      statusFg = Colors.green.shade800;
    }

    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: isHeldBack ? Colors.red.shade300 : Colors.grey.shade200,
          width: isHeldBack ? 1.5 : 1,
        ),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: s.isGraduated
            ? null
            : () {
                setState(() {
                  if (isHeldBack) {
                    _excludedUserIds.remove(s.userId);
                  } else {
                    _excludedUserIds.add(s.userId);
                  }
                });
              },
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          child: Row(
            children: [
              if (!s.isGraduated)
                Checkbox(
                  value: isHeldBack,
                  activeColor: Colors.red.shade700,
                  onChanged: (val) {
                    setState(() {
                      if (val == true) {
                        _excludedUserIds.add(s.userId);
                      } else {
                        _excludedUserIds.remove(s.userId);
                      }
                    });
                  },
                )
              else
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 12),
                  child: Icon(Icons.hourglass_bottom, color: Colors.orange, size: 22),
                ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            s.fullName,
                            style: const TextStyle(
                              fontWeight: FontWeight.bold,
                              fontSize: 15,
                              color: Color(0xFF1E293B),
                            ),
                          ),
                        ),
                        if (s.rollNumber != null && s.rollNumber!.isNotEmpty)
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                            decoration: BoxDecoration(
                              color: Colors.blue.shade50,
                              borderRadius: BorderRadius.circular(6),
                            ),
                            child: Text(
                              s.rollNumber!,
                              style: TextStyle(
                                fontSize: 11,
                                fontWeight: FontWeight.bold,
                                color: Colors.blue.shade900,
                              ),
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 3),
                    Text(
                      '${s.branch} • Year ${s.year}, Sem ${s.semester} • ${s.email}',
                      style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                    ),
                    const SizedBox(height: 6),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                      decoration: BoxDecoration(
                        color: statusBg,
                        borderRadius: BorderRadius.circular(6),
                      ),
                      child: Text(
                        statusText,
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.bold,
                          color: statusFg,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
