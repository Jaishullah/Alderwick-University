class RegistrationView {
  const RegistrationView({
    this.campus = '',
    this.term = '',
    this.query = '',
    this.page = 1,
    this.offset = 0,
    this.expandedSection,
  });

  final String campus, term, query;
  final int page;
  final double offset;
  final int? expandedSection;

  factory RegistrationView.fromJson(Map<String, dynamic> data) {
    final campus = data['campus'];
    final term = data['term'];
    final query = data['query'];
    final page = data['page'];
    final offset = data['offset'];
    final expandedSection = data['expandedSection'];
    return RegistrationView(
      campus: campus is String ? campus : '',
      term: term is String ? term : '',
      query: query is String ? query : '',
      page: page is int && page > 0 ? page : 1,
      offset: offset is num && offset.isFinite && offset >= 0 ? offset.toDouble() : 0,
      expandedSection: expandedSection is int && expandedSection > 0 ? expandedSection : null,
    );
  }

  Map<String, dynamic> toJson() => {
        'campus': campus,
        'term': term,
        'query': query,
        'page': page,
        'offset': offset,
        'expandedSection': expandedSection,
      };
}
