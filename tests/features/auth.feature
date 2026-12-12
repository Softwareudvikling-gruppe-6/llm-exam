Feature: Sign up, log in, and access control

  @todo
  Scenario Outline: A username of 3 to 32 characters creates an account
    Given a guest user
    When the guest signs up with a "username" of <length> characters
    Then an account is created

    Examples:
      | length |
      | 3      |
      | 32     |

  @todo
  Scenario Outline: A username that is too short or too long is rejected
    Given a guest user
    When the guest signs up with a "username" of <length> characters
    Then the message "Username must contain 3-32 characters." is shown
    And no account is created

    Examples:
      | length |
      | 2      |
      | 33     |

  @todo
  Scenario: A username with a space is rejected
    Given a guest user
    When the guest signs up with the username "film fan"
    Then the message "Username may only contain letters, digits and _." is shown
    And no account is created

  @todo
  Scenario Outline: A password of 15 to 128 characters creates an account
    Given a guest user
    When the guest signs up with a "password" of <length> characters
    Then an account is created

    Examples:
      | length |
      | 15     |
      | 128    |

  @todo
  Scenario Outline: A password that is too short or too long is rejected
    Given a guest user
    When the guest signs up with a "password" of <length> characters
    Then the message "Password must contain 15-128 characters." is shown
    And no account is created

    Examples:
      | length |
      | 14     |
      | 129    |

  @todo
  Scenario: A wrong password does not log the guest in
    Given a guest user with the account "filmfan"
    When the guest logs in as "filmfan" with a wrong password
    Then the message "Invalid username or password." is shown
    And the guest stays on the login page

  @todo
  Scenario: A guest who opens the question page is sent to the login page
    Given a guest user
    When the guest opens the question page
    Then the guest is sent to the login page
    And no question field is shown